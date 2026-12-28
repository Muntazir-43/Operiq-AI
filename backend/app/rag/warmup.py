"""Pre-download and warm up the configured ONNX embedding model into local cache.

Run from backend directory before starting the server on a fresh installation:
    python -m app.rag.warmup
"""

import logging
import time

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.rag.embedding_service import FastEmbedService

logger = logging.getLogger(__name__)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    cache_dir = settings.embedding_cache_dir_path

    logger.info(
        "Warming up embedding model '%s' into %s ...",
        settings.embedding_model,
        cache_dir,
    )
    start = time.perf_counter()
    embedder = FastEmbedService(
        model_name=settings.embedding_model,
        cache_dir=cache_dir,
    )
    vec = embedder.embed_query("Operiq AI embedding model warmup check")
    elapsed = time.perf_counter() - start
    logger.info(
        "Embedding model ready (dim=%d, elapsed=%.2fs, cache=%s).",
        len(vec),
        elapsed,
        cache_dir,
    )


if __name__ == "__main__":
    main()
