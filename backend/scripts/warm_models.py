"""
Pre-warm FastEmbed local embedding model at build time.

WHAT: Downloads BAAI/bge-small-en-v1.5 into FASTEMBED_CACHE_PATH during Render build.
WHY: Prevents a cold-start download delay and OOM spike on the first user request.
ALTERNATIVE REJECTED: Lazy download at runtime — causes 502/timeout on free tier.
FAILS WHEN: Network is unavailable at build time or FASTEMBED_CACHE_PATH is unwritable.
"""

import logging
import os
from pathlib import Path

from fastembed import TextEmbedding

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("repoask.warm")


def main() -> None:
    cache_path = os.getenv("FASTEMBED_CACHE_PATH", "./.cache/fastembed")
    Path(cache_path).mkdir(parents=True, exist_ok=True)
    model_name = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    logger.info("warming_model model=%s cache_dir=%s", model_name, cache_path)
    model = TextEmbedding(model_name=model_name, cache_dir=cache_path, threads=1)
    list(model.embed(["warmup"]))
    logger.info("warming_done model=%s", model_name)


if __name__ == "__main__":
    main()

