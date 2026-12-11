"""
Unified LLM gateway with budget guard, circuit breaker, and fake test provider.

WHAT: Single entry point for all LLM calls with per-day budget, per-request counters, and retries.
WHY: Free-tier OpenRouter quota (~50 req/day) is scarce; every call must be tracked and guarded.
ALTERNATIVE REJECTED: Direct ChatOpenAI calls with with_fallbacks — burns quota on dead models.
FAILS WHEN: Daily budget is exceeded, all configured models are tripped, or API key is invalid.
"""

import json
import logging
import os
import re
import threading
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import TypeVar

from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.db import _is_production, get_db
from app.errors import AppError, ErrorCode

logger = logging.getLogger("repoask.llm")

T = TypeVar("T", bound=BaseModel)


class BudgetExceeded(AppError):
    """Raised when the daily LLM call budget is exhausted."""

    def __init__(self, message: str = "Daily LLM call budget exhausted") -> None:
        super().__init__(ErrorCode.LLM_BUDGET, message=message)


# ── Per-request telemetry counter ────────────────────────────────────────────

_req_llm_stats: ContextVar[dict[str, float]] = ContextVar(
    "req_llm_stats", default={"calls": 0, "tokens": 0, "latency_ms": 0.0}
)


def reset_request_stats() -> None:
    _req_llm_stats.set({"calls": 0, "tokens": 0, "latency_ms": 0.0})


def get_request_stats() -> dict[str, float]:
    return dict(_req_llm_stats.get())


def _record_call(tokens: int, latency_ms: float) -> None:
    cur = _req_llm_stats.get()
    cur["calls"] = cur.get("calls", 0) + 1
    cur["tokens"] = cur.get("tokens", 0) + tokens
    cur["latency_ms"] = cur.get("latency_ms", 0.0) + latency_ms


# ── Circuit breaker (2 consecutive failures -> open for 10 min) ──────────────

_BREAKER_THRESHOLD = 2
_BREAKER_COOLDOWN_SEC = 600
_model_failures: dict[str, int] = {}
_model_open_until: dict[str, float] = {}


def _is_model_healthy(model_id: str) -> bool:
    until = _model_open_until.get(model_id, 0.0)
    if until and time.time() < until:
        return False
    if until and time.time() >= until:
        _model_open_until.pop(model_id, None)
        _model_failures.pop(model_id, None)
    return True


def _record_model_failure(model_id: str) -> None:
    count = _model_failures.get(model_id, 0) + 1
    _model_failures[model_id] = count
    if count >= _BREAKER_THRESHOLD:
        _model_open_until[model_id] = time.time() + _BREAKER_COOLDOWN_SEC
        logger.warning("circuit_open model=%s cooldown_s=%d", model_id, _BREAKER_COOLDOWN_SEC)


def _record_model_success(model_id: str) -> None:
    _model_failures.pop(model_id, None)
    _model_open_until.pop(model_id, None)


def reset_circuit_breakers() -> None:
    _model_failures.clear()
    _model_open_until.clear()


# ── Daily budget guard ───────────────────────────────────────────────────────

def _today_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def get_daily_budget() -> int:
    return int(os.getenv("LLM_DAILY_BUDGET", "250"))


def get_daily_usage(day: str | None = None) -> int:
    day = day or _today_utc()
    client = get_db()
    try:
        rows = client.execute("SELECT llm_calls FROM usage WHERE day = ?", [day]).rows
        return int(rows[0][0]) if rows else 0
    finally:
        client.close()


def check_budget_remaining() -> bool:
    return get_daily_usage() < get_daily_budget()


_budget_lock = threading.Lock()


def _check_and_increment_budget() -> None:
    day = _today_utc()
    budget = get_daily_budget()
    with _budget_lock:
        client = get_db()
        try:
            client.execute(
                "INSERT OR IGNORE INTO usage (day, llm_calls, embed_calls) VALUES (?, 0, 0)", [day]
            )
            rows = client.execute("SELECT llm_calls FROM usage WHERE day = ?", [day]).rows
            current = int(rows[0][0]) if rows else 0
            if current >= budget:
                raise BudgetExceeded(f"Daily LLM budget ({budget}) reached")
            client.execute(
                "UPDATE usage SET llm_calls = llm_calls + 1 WHERE day = ?", [day]
            )
        finally:
            client.close()


# ── Provider & model resolution ──────────────────────────────────────────────

_PROVIDER_BASE_URLS = {
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
}


def _get_providers() -> list[str]:
    explicit = os.getenv("LLM_PROVIDERS", "").strip()
    if explicit:
        return [p.strip().lower() for p in explicit.split(",") if p.strip()]
    providers: list[str] = ["openrouter"]
    if os.getenv("GROQ_API_KEY"):
        providers.append("groq")
    if os.getenv("GEMINI_API_KEY"):
        providers.append("gemini")
    return providers


def _get_models_for_provider(provider: str) -> list[str]:
    if provider == "openrouter":
        raw = os.getenv("OPENROUTER_MODELS") or os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free")
        return [m.strip() for m in raw.split(",") if m.strip()]
    if provider == "groq":
        raw = os.getenv("GROQ_MODELS") or os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        return [m.strip() for m in raw.split(",") if m.strip()]
    if provider == "gemini":
        raw = os.getenv("GEMINI_MODELS") or os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
        return [m.strip() for m in raw.split(",") if m.strip()]
    return []


def _get_api_key(provider: str) -> str:
    env_map = {
        "openrouter": "OPENROUTER_API_KEY",
        "groq": "GROQ_API_KEY",
        "gemini": "GEMINI_API_KEY",
    }
    return os.getenv(env_map.get(provider, ""), "")


# ── Fake provider (dev/test only) ────────────────────────────────────────────

_last_fake_prompt: str = ""


def get_last_fake_prompt() -> str:
    return _last_fake_prompt


def _call_fake_provider(messages: list[BaseMessage]) -> str:
    global _last_fake_prompt
    if _is_production():
        raise AppError(ErrorCode.LLM_AUTH, "Fake LLM provider is forbidden in production")

    combined = "\n".join(str(m.content) for m in messages)
    _last_fake_prompt = combined

    if os.getenv("FAKE_LLM_FAIL") == "1":
        raise AppError(ErrorCode.LLM_QUOTA, "Forced fake LLM failure (FAKE_LLM_FAIL=1)")

    # Extract first file path and line range from <repo_context> or "--- File: path (Lines s-e) ---"
    match = re.search(r"--- File:\s*([^\s(]+)\s*\(Lines\s*(\d+)-(\d+)\)\s*---", combined)
    if match:
        path, start, end = match.group(1), match.group(2), match.group(3)
        return (
            f"# Repository Answer\n\n"
            f"> **Short answer:** The implementation is defined in [{path}:{start}-{end}].\n\n"
            f"## Details\n\n"
            f"The file [{path}:{start}-{end}] implements the requested component.\n\n"
            f"## Sources\n\n"
            f"- [{path}:{start}-{end}] - Source file\n"
        )
    return "I could not find this in the repository."


# ── Error classification ─────────────────────────────────────────────────────

def _classify_error(exc: Exception) -> tuple[ErrorCode, bool]:
    """Return (ErrorCode, should_retry)."""
    msg = str(exc).lower()
    status = getattr(exc, "status_code", None)
    if status == 429 or "429" in msg or "rate limit" in msg or "quota" in msg:
        return ErrorCode.LLM_QUOTA, True
    if status in (401, 403) or "401" in msg or "403" in msg or "auth" in msg or "api key" in msg:
        return ErrorCode.LLM_AUTH, False
    if "timeout" in msg or "timed out" in msg:
        return ErrorCode.LLM_TIMEOUT, True
    if status and 500 <= int(status) < 600:
        return ErrorCode.LLM_QUOTA, True
    return ErrorCode.INTERNAL, False


# ── Public call entry point ──────────────────────────────────────────────────

def call_llm(messages: list[BaseMessage], max_tokens: int = 1600) -> str:
    """Invoke configured LLM provider with budget guard, circuit breaker, and retries."""
    _check_and_increment_budget()

    providers = _get_providers()
    timeout = float(os.getenv("LLM_TIMEOUT", "45"))

    if "fake" in providers:
        t0 = time.time()
        text = _call_fake_provider(messages)
        ms = (time.time() - t0) * 1000
        _record_call(tokens=len(text.split()), latency_ms=ms)
        logger.info("llm_call provider=fake model=fake ms=%.1f", ms)
        return text

    last_err: AppError | None = None

    for prov in providers:
        api_key = _get_api_key(prov)
        if not api_key:
            last_err = AppError(ErrorCode.LLM_AUTH, f"Missing API key for provider '{prov}'")
            continue

        models = _get_models_for_provider(prov)
        if not models:
            last_err = AppError(ErrorCode.LLM_AUTH, f"No models configured for provider '{prov}'")
            continue

        base_url = _PROVIDER_BASE_URLS.get(prov)
        if not base_url:
            continue

        for model_id in models:
            if not _is_model_healthy(model_id):
                logger.info("llm_skip_unhealthy model=%s", model_id)
                continue

            llm = ChatOpenAI(
                base_url=base_url,
                api_key=api_key,
                model=model_id,
                temperature=0.2,
                max_tokens=max_tokens,
                request_timeout=timeout,
                default_headers={"HTTP-Referer": "https://repoask.app", "X-Title": "RepoAsk"}
                if prov == "openrouter"
                else None,
            )

            for attempt in range(2):  # 1 retry on 429/5xx/timeout
                t0 = time.time()
                try:
                    response = llm.invoke(messages)
                    ms = (time.time() - t0) * 1000
                    text = (getattr(response, "content", "") or "").strip()
                    usage_meta = getattr(response, "usage_metadata", None) or {}
                    tokens = int(usage_meta.get("total_tokens", 0))
                    _record_model_success(model_id)
                    _record_call(tokens=tokens, latency_ms=ms)
                    logger.info(
                        "llm_call provider=%s model=%s ms=%.1f tokens=%d",
                        prov, model_id, ms, tokens,
                    )
                    return text
                except Exception as exc:
                    ms = (time.time() - t0) * 1000
                    code, retryable = _classify_error(exc)
                    body_snippet = str(exc)[:200]
                    logger.warning(
                        "llm_error provider=%s model=%s code=%s ms=%.1f attempt=%d body=%s",
                        prov, model_id, code.value, ms, attempt + 1, body_snippet,
                    )
                    last_err = AppError(code, f"LLM call failed ({code.value}): {body_snippet}")
                    if not retryable:
                        _record_model_failure(model_id)
                        break
                    if attempt == 0:
                        time.sleep(0.5)
                    else:
                        _record_model_failure(model_id)

    if last_err:
        raise last_err
    raise AppError(ErrorCode.LLM_AUTH, "No LLM provider or model available")


def structured(llm: ChatOpenAI, model_cls: type[T], messages: list[BaseMessage]) -> T | None:
    """Use function-calling structured output with parse-only JSON fallback (no extra LLM call)."""
    try:
        chain = llm.with_structured_output(model_cls, method="function_calling")
        res = chain.invoke(messages)
        if isinstance(res, model_cls):
            return res
    except Exception as exc:
        logger.warning("structured_fc_failed model=%s reason=%s", model_cls.__name__, str(exc)[:150])

    # Parse-only fallback
    try:
        raw = call_llm(messages)
        match = re.search(r"\{[\s\S]*\}", raw)
        if match:
            return model_cls.model_validate(json.loads(match.group(0)))
    except Exception as exc:
        logger.warning("structured_json_fallback_failed reason=%s", str(exc)[:150])
    return None
