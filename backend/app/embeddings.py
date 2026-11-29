"""
Embedding generation with per-repository model pinning.

WHAT: Generates text embeddings using local FastEmbed (default) or OpenRouter.
WHY: Prevents silent cloud-to-local fallback that mixes incompatible vector spaces.
ALTERNATIVE REJECTED: Always calling OpenRouter and falling back on 429 — mixes dimensions.
FAILS WHEN: The configured provider is unavailable or stored repo dimensions mismatch.
"""

import gc
import logging
import os
from typing import Optional

import httpx

from app.errors import AppError, ErrorCode

logger = logging.getLogger("repoask.embeddings")

DEFAULT_LOCAL_MODEL = "BAAI/bge-small-en-v1.5"
DEFAULT_LOCAL_DIM = 384
DEFAULT_CLOUD_MODEL = "nvidia/nemotron-3.5-embed-1b:free"
DEFAULT_CLOUD_DIM = 1024

_embedding_instances: dict[str, object] = {}


def get_embed_provider() -> str:
    return os.getenv("EMBED_PROVIDER", "local").strip().lower()


def get_embed_spec(provider: Optional[str] = None, model_name: Optional[str] = None) -> tuple[str, int]:
    """Return (model_name, expected_dim) for the given or configured provider."""
    prov = (provider or get_embed_provider()).lower()
    if prov == "openrouter":
        m = model_name or os.getenv("OPENROUTER_EMBED_MODEL", DEFAULT_CLOUD_MODEL)
        dim = int(os.getenv("OPENROUTER_EMBED_DIM", str(DEFAULT_CLOUD_DIM)))
        return m, dim
    m = model_name or os.getenv("EMBED_MODEL", DEFAULT_LOCAL_MODEL)
    dim = int(os.getenv("EMBED_DIM", str(DEFAULT_LOCAL_DIM)))
    return m, dim


def _openrouter_embed(texts: list[str], model: str) -> list[list[float]]:
    """Generate embeddings via OpenRouter API. Raises AppError on failure (no silent fallback)."""
    api_key = os.getenv("OPENROUTER_API_KEY", "")
    if not api_key:
        raise AppError(ErrorCode.LLM_AUTH, "OPENROUTER_API_KEY is required for openrouter embeddings")

    all_embeddings: list[list[float]] = []
    chunk_batch = 20

    for i in range(0, len(texts), chunk_batch):
        batch = texts[i : i + chunk_batch]
        try:
            res = httpx.post(
                "https://openrouter.ai/api/v1/embeddings",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "HTTP-Referer": "https://repoask.app",
                    "X-Title": "RepoAsk",
                    "Content-Type": "application/json",
                },
                json={"model": model, "input": batch},
                timeout=25.0,
            )
        except httpx.TimeoutException as exc:
            raise AppError(ErrorCode.LLM_TIMEOUT, f"Embedding request timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise AppError(ErrorCode.LLM_QUOTA, f"Embedding HTTP error: {exc}") from exc

        if res.status_code == 429:
            raise AppError(ErrorCode.LLM_QUOTA, "OpenRouter embedding rate limit exceeded")
        if res.status_code in (401, 403):
            raise AppError(ErrorCode.LLM_AUTH, "OpenRouter embedding authentication failed")
        if res.status_code != 200:
            raise AppError(
                ErrorCode.INTERNAL,
                f"OpenRouter embedding failed ({res.status_code}): {res.text[:200]}",
            )

        data = res.json().get("data", [])
        data.sort(key=lambda x: x.get("index", 0))
        all_embeddings.extend([item["embedding"] for item in data])

    if len(all_embeddings) != len(texts):
        raise AppError(ErrorCode.INTERNAL, "Embedding count mismatch from OpenRouter")
    return all_embeddings


def get_embedding_model(model_name: str = DEFAULT_LOCAL_MODEL):
    """Returns a shared, single-threaded FastEmbed model."""
    if model_name not in _embedding_instances:
        from fastembed import TextEmbedding

        cache_dir = os.getenv("FASTEMBED_CACHE_PATH") or None
        _embedding_instances[model_name] = TextEmbedding(
            model_name=model_name,
            cache_dir=cache_dir,
            threads=1,
        )
    return _embedding_instances[model_name]


def embed_texts(
    texts: list[str],
    batch_size: int = 8,
    provider: Optional[str] = None,
    model_name: Optional[str] = None,
) -> list[list[float]]:
    """Embed texts using the explicit provider/model (never silently switches spaces)."""
    if not texts:
        return []
    prov = (provider or get_embed_provider()).lower()
    resolved_model, _ = get_embed_spec(prov, model_name)

    if prov == "openrouter":
        return _openrouter_embed(texts, resolved_model)

    model = get_embedding_model(resolved_model)
    embeddings = [emb.tolist() for emb in model.embed(texts, batch_size=batch_size)]
    gc.collect()
    return embeddings


def embed_query(
    query: str,
    provider: Optional[str] = None,
    model_name: Optional[str] = None,
) -> list[float]:
    """Embeds a single search query."""
    return embed_texts([query], batch_size=1, provider=provider, model_name=model_name)[0]
