"""Structured logging configuration with per-request correlation IDs."""

import logging
import sys
from contextvars import ContextVar

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
agent_request_ctx: ContextVar[bool] = ContextVar("agent_request", default=False)


class RequestIdFilter(logging.Filter):
    """Attach the current request_id to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if agent_request_ctx.get() and record.name.split(".", 1)[0] in {
            "openai",
            "httpx",
            "httpcore",
            "langchain",
            "langchain_core",
            "langchain_openai",
            "langgraph",
            "langsmith",
        }:
            return False
        record.request_id = request_id_ctx.get()
        return True


def configure_logging(log_level: str = "INFO") -> None:
    """Configure application-wide structured console logging."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)s | req=%(request_id)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    )

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    root.addHandler(handler)
