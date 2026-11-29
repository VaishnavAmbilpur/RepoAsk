"""
RepoAsk FastAPI application entry point.

WHAT: HTTP endpoints, middleware, error handlers, and SSE streaming.
WHY: Single entry point that wires up all concerns: errors, CORS, rate limiting, caching.
ALTERNATIVE REJECTED: Multiple routers in separate files — adds complexity for a small API.
FAILS WHEN: A new endpoint is added but not covered by error handlers or rate limiting.
"""

import hashlib
import hmac
import json
import logging
import os
import sys
import shutil
import time
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

import asyncio
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from app.db import get_db, init_db, _is_production
from app.errors import AppError, ErrorCode
from app.ingest import ingest_repository
from app.llm import check_budget_remaining

load_dotenv(override=False)

# ── Logging ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("repoask")

# ── Context var for request id ───────────────────────────────────────────────

request_id_var: ContextVar[str] = ContextVar("request_id", default="")

# ── Rate limiter (in-memory) ────────────────────────────────────────────────

REQUESTS_PER_IP_PER_HOUR = int(os.getenv("REQUESTS_PER_IP_PER_HOUR", "60"))
_rate_buckets: dict[str, list[float]] = defaultdict(list)


def _get_client_ip(request: Request) -> str:
    """Extract client IP from X-Forwarded-For (leftmost entry behind Render proxy) or direct."""
    # Render sets X-Forwarded-For with the real client IP as the leftmost entry.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _check_rate_limit(ip: str) -> int | None:
    """Returns retry_after seconds if rate limited, else None."""
    now = time.time()
    window = 3600  # 1 hour
    bucket = _rate_buckets[ip]
    # Prune old entries
    _rate_buckets[ip] = [t for t in bucket if now - t < window]
    bucket = _rate_buckets[ip]
    if len(bucket) >= REQUESTS_PER_IP_PER_HOUR:
        oldest = min(bucket)
        retry_after = int(oldest + window - now) + 1
        return max(retry_after, 1)
    bucket.append(now)
    return None


# ── Answer cache helpers ────────────────────────────────────────────────────

def _normalize_question(q: str) -> str:
    """Lowercase, collapse spaces, strip trailing ?."""
    import re
    return re.sub(r"\s+", " ", q.lower().strip()).rstrip("?")


def _question_hash(q: str) -> str:
    return hashlib.sha256(_normalize_question(q).encode()).hexdigest()[:16]


def _cache_lookup(repo_id: str, qhash: str) -> dict | None:
    try:
        client = get_db()
        rows = client.execute(
            "SELECT answer_json FROM answers WHERE repo_id = ? AND qhash = ?",
            [repo_id, qhash],
        ).rows
        client.close()
        if rows:
            return json.loads(rows[0][0])
    except Exception as exc:
        logger.warning("cache_lookup_failed reason=%s", exc)
    return None


def _cache_store(repo_id: str, qhash: str, answer: dict) -> None:
    try:
        client = get_db()
        client.execute(
            "INSERT OR REPLACE INTO answers (repo_id, qhash, answer_json) VALUES (?, ?, ?)",
            [repo_id, qhash, json.dumps(answer)],
        )
        client.close()
    except Exception as exc:
        logger.warning("cache_store_failed reason=%s", exc)


# ── Per-IP daily usage limits ───────────────────────────────────────────────

def _daily_salt() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _ip_hash(ip: str) -> str:
    return hashlib.sha256(f"{ip}:{_daily_salt()}".encode()).hexdigest()[:16]


def _is_admin(request: Request) -> bool:
    expected = os.getenv("ADMIN_TOKEN", "")
    provided = request.headers.get("x-admin-token", "")
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided, expected)


def _get_ip_counts(ip_h: str) -> tuple[int, int]:
    day = _daily_salt()
    client = get_db()
    try:
        rows = client.execute(
            "SELECT fresh_count, index_count FROM ip_usage WHERE day = ? AND ip_hash = ?",
            [day, ip_h],
        ).rows
        if rows:
            return int(rows[0][0]), int(rows[0][1])
        return 0, 0
    finally:
        client.close()


def _increment_ip_count(ip_h: str, field: str) -> None:
    day = _daily_salt()
    client = get_db()
    try:
        rows = client.execute(
            "SELECT fresh_count, index_count FROM ip_usage WHERE day = ? AND ip_hash = ?",
            [day, ip_h],
        ).rows
        if rows:
            client.execute(
                f"UPDATE ip_usage SET {field} = {field} + 1 WHERE day = ? AND ip_hash = ?",
                [day, ip_h],
            )
        else:
            f_val = 1 if field == "fresh_count" else 0
            i_val = 1 if field == "index_count" else 0
            client.execute(
                "INSERT INTO ip_usage (day, ip_hash, fresh_count, index_count) VALUES (?, ?, ?, ?)",
                [day, ip_h, f_val, i_val],
            )
    finally:
        client.close()


def _degraded_limit_response(repo_id: str, question: str, limit_reason: str, degraded_reason: str) -> dict:
    from app.ask import search_code
    chunks = search_code(repo_id, question, top_k=5)
    citations = [
        {"path": c["path"], "start_line": c["start_line"], "end_line": c["end_line"]}
        for c in chunks
    ]
    bullets = "\n".join(f"- [{c['path']}:{c['start_line']}-{c['end_line']}]" for c in chunks)
    ans = (
        f"# Relevant Repository Files (Degraded Mode)\n\n"
        f"> **Notice:** Limit reached (`{limit_reason}`). Showing top matching files:\n\n"
        f"{bullets}\n"
    )
    return {
        "answer": ans,
        "citations": citations,
        "retrieved_chunks": [{"path": c["path"], "lines": f"{c['start_line']}-{c['end_line']}"} for c in chunks],
        "verified_files_count": len(citations),
        "degraded": True,
        "degraded_reason": degraded_reason,
        "limit_reason": limit_reason,
        "llm_calls": 0,
    }


# ── Lifespan ─────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup banner
    env = os.getenv("ENV", "dev")
    db_url = os.getenv("TURSO_DATABASE_URL", "file:local.db")
    db_host = db_url.split("//")[-1].split("/")[0] if "//" in db_url else "local"
    db_mode = "turso" if db_url.startswith(("libsql://", "https://")) else "local"
    frontend_origin = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
    has_key = bool(os.getenv("OPENROUTER_API_KEY"))
    git_ver = "missing"
    try:
        git_path = shutil.which("git")
        if git_path:
            import subprocess
            result = subprocess.run(["git", "--version"], capture_output=True, text=True, timeout=5)
            git_ver = result.stdout.strip() if result.returncode == 0 else "missing"
    except Exception:
        pass

    model_id = os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free")

    logger.info(
        "startup env=%s python=%s db_mode=%s db_host=%s "
        "frontend_origin=%s git=%s api_key_present=%s model=%s",
        env, f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        db_mode, db_host, frontend_origin, git_ver, has_key, model_id,
    )

    init_db()
    yield


app = FastAPI(
    title="RepoAsk API",
    description="Ask any GitHub repo anything - Backend Engine powered by LangGraph & LangChain",
    version="0.3.0",
    lifespan=lifespan,
)


# ── CORS ─────────────────────────────────────────────────────────────────────

def _get_cors_origins() -> list[str]:
    """CORS from FRONTEND_ORIGIN (comma-separated). '*' only when CORS_ALLOW_ALL=1 and not production."""
    if os.getenv("CORS_ALLOW_ALL") == "1" and not _is_production():
        return ["*"]
    raw = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
    return [o.strip() for o in raw.split(",") if o.strip()]


app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


# ── Request ID middleware ────────────────────────────────────────────────────

@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    rid = request.headers.get("x-request-id") or str(uuid.uuid4())[:8]
    request_id_var.set(rid)
    start = time.time()

    # Rate limiting
    ip = _get_client_ip(request)
    retry_after = _check_rate_limit(ip)
    if retry_after is not None:
        err = AppError(ErrorCode.RATE_LIMITED, hint=f"Retry after {retry_after}s")
        body = err.to_dict(rid)
        body["error"]["retry_after"] = retry_after
        return JSONResponse(status_code=429, content=body, headers={"X-Request-ID": rid})

    response: Response = await call_next(request)
    elapsed = int((time.time() - start) * 1000)
    response.headers["X-Request-ID"] = rid

    logger.info(
        "method=%s path=%s status=%s ms=%d request_id=%s",
        request.method, request.url.path, response.status_code, elapsed, rid,
    )
    return response


# ── Error handlers ───────────────────────────────────────────────────────────

@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    rid = request_id_var.get("")
    logger.error("app_error code=%s message=%s request_id=%s", exc.code.value, exc.message, rid)
    return JSONResponse(status_code=exc.status, content=exc.to_dict(rid), headers={"X-Request-ID": rid})


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    rid = request_id_var.get("")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": "HTTP_ERROR",
                "message": str(exc.detail),
                "hint": "",
                "request_id": rid,
            }
        },
        headers={"X-Request-ID": rid},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    rid = request_id_var.get("")
    logger.exception("unhandled_error request_id=%s", rid)
    err = AppError(ErrorCode.INTERNAL, "An internal error occurred")
    return JSONResponse(status_code=500, content=err.to_dict(rid), headers={"X-Request-ID": rid})


# ── Request schemas ──────────────────────────────────────────────────────────

class RepoRequest(BaseModel):
    url: str

class AskRequest(BaseModel):
    question: str
    conversation_id: str | None = None

class LegacyAskRequest(BaseModel):
    repo_id: str
    question: str
    conversation_id: str | None = None

# ── Health ───────────────────────────────────────────────────────────────────

@app.get("/")
def root():
    return {"message": "RepoAsk API is running!", "docs": "/docs"}

@app.get("/healthz")
async def health_check():
    return {"status": "ok"}

@app.get("/readyz")
async def readiness_check():
    """Per-check readiness: db, db_persistent, api_key_present, git_available."""
    checks: dict[str, dict[str, Any]] = {}
    all_ok = True

    # DB connectivity
    try:
        client = get_db()
        client.execute("SELECT 1")
        client.close()
        checks["db"] = {"ok": True, "detail": "connected"}
    except Exception as exc:
        checks["db"] = {"ok": False, "detail": str(exc)}
        all_ok = False

    # DB persistence
    db_url = os.getenv("TURSO_DATABASE_URL", "file:local.db")
    is_persistent = db_url.startswith(("libsql://", "https://"))
    checks["db_persistent"] = {
        "ok": is_persistent,
        "detail": "turso" if is_persistent else "local file (not persistent)",
    }
    if _is_production() and not is_persistent:
        all_ok = False

    # API key
    has_key = bool(os.getenv("OPENROUTER_API_KEY"))
    checks["api_key_present"] = {"ok": has_key, "detail": "set" if has_key else "missing"}

    # Git
    git_ok = bool(shutil.which("git"))
    checks["git_available"] = {"ok": git_ok, "detail": "found" if git_ok else "missing"}
    if not git_ok:
        all_ok = False

    result: dict[str, Any] = {"status": "ok" if all_ok else "degraded", "checks": checks}
    commit = os.getenv("RENDER_GIT_COMMIT")
    if commit:
        result["commit"] = commit

    status_code = 200 if all_ok else 503
    return JSONResponse(content=result, status_code=status_code)


# ── v1 prefix shim (frontend calls /api/v1/…) ────────────────────────────────

API = "/api/v1"

# ── Repos ────────────────────────────────────────────────────────────────────

@app.get(f"{API}/repos")
@app.get("/api/repos")
def list_repositories():
    """Returns all indexed repositories."""
    client = get_db()
    result = client.execute(
        "SELECT id, owner, name, url, created_at FROM repositories ORDER BY created_at DESC"
    )
    client.close()
    repos = [
        {"id": r[0], "owner": r[1], "name": f"{r[1]}/{r[2]}", "url": r[3], "created_at": str(r[4])}
        for r in result.rows
    ]
    return {"repositories": repos}

@app.post(f"{API}/repos")
@app.post("/api/repos")
def index_repo(req: RepoRequest, request: Request):
    """Clones, chunks, embeds, and indexes any GitHub repository."""
    ip_h = _ip_hash(_get_client_ip(request))
    is_admin = _is_admin(request)
    index_limit = int(os.getenv("INDEX_PER_IP_PER_DAY", "3"))
    if not is_admin:
        _, idx_cnt = _get_ip_counts(ip_h)
        if idx_cnt >= index_limit:
            raise AppError(ErrorCode.RATE_LIMITED, f"Daily index limit ({index_limit}) reached for this IP")
    try:
        result = ingest_repository(req.url)
        if not is_admin:
            _increment_ip_count(ip_h, "index_count")
        return {"status": "success", "data": result}
    except AppError:
        raise
    except ValueError as ve:
        raise AppError(ErrorCode.URL_INVALID, str(ve))
    except Exception as exc:
        logger.exception("index_repo_failed request_id=%s", request_id_var.get(""))
        raise AppError(ErrorCode.INTERNAL, f"Failed to index repository: {exc}") from exc

@app.get(f"{API}/repos/{{repo_id}}")
def get_repo(repo_id: str):
    """Returns metadata for a single indexed repository."""
    client = get_db()
    rows = client.execute(
        "SELECT id, owner, name, url, created_at FROM repositories WHERE id = ?", [repo_id]
    ).rows

    file_rows = client.execute(
        "SELECT COUNT(*), (SELECT path FROM files WHERE repo_id = ? ORDER BY total_lines DESC LIMIT 1) FROM files WHERE repo_id = ?",
        [repo_id, repo_id]
    ).rows
    client.close()

    if not rows:
        raise AppError(ErrorCode.REPO_NOT_FOUND, f"Repository '{repo_id}' not found")

    r = rows[0]
    total_files = file_rows[0][0] if file_rows else 0
    first_file = file_rows[0][1] if file_rows else None
    return {
        "id": r[0],
        "owner": r[1],
        "name": f"{r[1]}/{r[2]}",
        "url": r[3],
        "pinned_commit": r[0][:8],
        "default_file": first_file,
        "files_count": total_files,
        "branch": "main"
    }

# ── Ask (SSE stream with live stages) ───────────────────────────────────────

@app.post(f"{API}/repos/{{repo_id}}/ask")
async def ask_stream(repo_id: str, req: AskRequest, request: Request):
    """Streams status stages, answer tokens, and verified citations over SSE."""
    rid = request_id_var.get("")

    # Verify repo exists
    client = get_db()
    repo_rows = client.execute("SELECT id FROM repositories WHERE id = ?", [repo_id]).rows
    client.close()
    if not repo_rows:
        raise AppError(ErrorCode.REPO_NOT_FOUND, f"Repository '{repo_id}' not found")

    def sse(event: str, data: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    async def generate():
        try:
            # Cache lookup
            qhash = _question_hash(req.question)
            cached = _cache_lookup(repo_id, qhash)
            if cached:
                cached["cached"] = True
                # Stream cached result
                yield sse("status", {"step": 1, "title": "Cache hit", "detail": "Using cached answer", "state": "done"})
                answer_text = cached.get("answer", "")
                words = answer_text.split(" ")
                for i, word in enumerate(words):
                    yield sse("token", {"text": word + " "})
                    if i % 6 == 0:
                        await asyncio.sleep(0.005)
                for citation in cached.get("citations", []):
                    yield sse("citation", citation)
                yield sse("done", {
                    "conversation_id": req.conversation_id or repo_id,
                    "cached": True,
                    "request_id": rid,
                })
                return

            # Check IP allowance and site budget BEFORE the graph
            ip_h = _ip_hash(_get_client_ip(request))
            is_admin = _is_admin(request)
            fresh_limit = int(os.getenv("FRESH_PER_IP_PER_DAY", "5"))

            pre_limit_result = None
            if not is_admin:
                fresh_cnt, _ = _get_ip_counts(ip_h)
                if fresh_cnt >= fresh_limit:
                    pre_limit_result = _degraded_limit_response(
                        repo_id, req.question, "ip_daily", ErrorCode.RATE_LIMITED.value
                    )

            if pre_limit_result is None and not check_budget_remaining():
                pre_limit_result = _degraded_limit_response(
                    repo_id, req.question, "site_daily", ErrorCode.LLM_BUDGET.value
                )

            if pre_limit_result is not None:
                yield sse("status", {"step": 1, "node": "limit", "title": "Limit reached", "detail": pre_limit_result["limit_reason"], "state": "done"})
                result = pre_limit_result
            else:
                import app.ask as ask_mod
                if ask_mod.ask_repo.__module__ != "app.ask":
                    result = await asyncio.to_thread(ask_mod.ask_repo, repo_id, req.question, req.conversation_id)
                    yield sse("status", {"step": 1, "node": "retrieve", "title": "Searched the repo", "detail": "Found matching files", "state": "done"})
                else:
                    from app.graph import stream_repoask_graph
                    from app.llm import get_request_stats, reset_request_stats

                    def _run_streamed():
                        reset_request_stats()
                        updates = []
                        merged = {
                            "clean_answer": "",
                            "citations": [],
                            "retrieved_chunks": [],
                            "verified_files_count": 0,
                            "abstain": False,
                            "degraded": False,
                            "degraded_reason": "",
                        }
                        for node_name, node_out in stream_repoask_graph(repo_id, req.question, req.conversation_id):
                            updates.append((node_name, node_out))
                            merged.update(node_out)
                        stats = get_request_stats()
                        merged["llm_calls"] = int(stats.get("calls", 0))
                        return updates, merged

                    ask_task = asyncio.create_task(asyncio.to_thread(_run_streamed))
                    while not ask_task.done():
                        await asyncio.sleep(2.5)
                        if not ask_task.done():
                            yield ": ping\n\n"

                    updates, merged = await ask_task
                    for step_idx, (node_name, node_out) in enumerate(updates, 1):
                        detail = node_name
                        if node_name == "retrieve":
                            cnt = len(node_out.get("retrieved_chunks", []))
                            detail = f"Found {cnt} chunks"
                        elif node_name == "verify":
                            detail = f"Verified {node_out.get('verified_files_count', 0)} files"
                        yield sse("status", {
                            "step": min(step_idx, 3),
                            "node": node_name,
                            "title": node_name.replace("_", " ").title(),
                            "detail": detail,
                            "state": "done",
                        })

                    result = {
                        "answer": merged.get("clean_answer", ""),
                        "citations": merged.get("citations", []),
                        "retrieved_chunks": [{"path": c["path"], "lines": f"{c['start_line']}-{c['end_line']}"} for c in merged.get("retrieved_chunks", [])],
                        "verified_files_count": merged.get("verified_files_count", 0),
                        "abstain": bool(merged.get("abstain", False)),
                        "degraded": bool(merged.get("degraded", False)),
                        "degraded_reason": merged.get("degraded_reason", ""),
                        "llm_calls": merged.get("llm_calls", 0),
                    }

                if (
                    not is_admin
                    and result.get("llm_calls", 0) > 0
                    and not result.get("degraded")
                    and not result.get("abstain")
                ):
                    _increment_ip_count(ip_h, "fresh_count")

            citations = result.get("citations", [])
            file_count = result.get("verified_files_count") or len(citations) or 0

            answer_text = result.get("answer", "")
            words = answer_text.split(" ")
            for i, word in enumerate(words):
                yield sse("token", {"text": word + " "})
                if i % 6 == 0:
                    await asyncio.sleep(0.008)

            for citation in citations:
                yield sse("citation", citation)

            # Cache the result (never cache degraded answers)
            if not result.get("degraded"):
                _cache_store(repo_id, qhash, result)

            # Degraded info
            done_data: dict[str, Any] = {
                "conversation_id": req.conversation_id or repo_id,
                "verified_files_count": len(citations) or file_count,
                "request_id": rid,
            }
            if result.get("degraded"):
                done_data["degraded"] = True
                done_data["degraded_reason"] = result.get("degraded_reason", "")
            if result.get("limit_reason"):
                done_data["limit_reason"] = result.get("limit_reason")

            yield sse("done", done_data)

        except AppError as exc:
            yield sse("error", {
                "code": exc.code.value,
                "message": exc.message,
                "hint": exc.hint,
                "request_id": rid,
            })
        except Exception as exc:
            logger.exception("ask_stream_error request_id=%s", rid)
            yield sse("error", {
                "code": "INTERNAL",
                "message": "An internal error occurred",
                "hint": "",
                "request_id": rid,
            })

    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "Content-Type": "text/event-stream",
        "X-Accel-Buffering": "no",
        "X-Request-ID": rid,
    }
    return StreamingResponse(generate(), media_type="text/event-stream", headers=headers)


@app.post("/api/ask")
def ask_synchronous(req: LegacyAskRequest):
    """Synchronous JSON endpoint executing the LangGraph RAG pipeline."""
    from app.ask import ask_repo
    return ask_repo(req.repo_id, req.question)


@app.post(f"{API}/repos/{{repo_id}}/ask/sync")
def ask_repo_sync(repo_id: str, req: AskRequest):
    """Synchronous JSON endpoint for a specific repository."""
    from app.ask import ask_repo
    return ask_repo(repo_id, req.question)


# ── File viewer ──────────────────────────────────────────────────────────────

@app.get(f"{API}/repos/{{repo_id}}/file")
@app.get("/api/repos/{repo_id}/file")
def fetch_file(repo_id: str, path: str, start: int = 1, end: int = 0):
    """Returns lines of a file for the code viewer modal."""
    from app.ask import get_file_content
    try:
        return get_file_content(repo_id, path, start, end)
    except Exception as exc:
        raise AppError(ErrorCode.REPO_NOT_FOUND, str(exc))
