"""Structured logging module with sensitive data sanitization and request tracing."""

import logging
import re
import sys
from typing import Any, Dict


SENSITIVE_PATTERNS = [
    re.compile(r'(password|api_key|secret|token|authorization|credential)["\']?\s*[:=]\s*["\']?([^"\'\s,;]+)', re.IGNORECASE),
]


def sanitize_message(msg: str) -> str:
    """Mask sensitive tokens, passwords, and API keys in logs."""
    sanitized = str(msg)
    for pattern in SENSITIVE_PATTERNS:
        sanitized = pattern.sub(r'\1: [REDACTED]', sanitized)
    return sanitized


class SanitizingFormatter(logging.Formatter):
    """Custom formatter that automatically scrubs sensitive credentials from output."""

    def format(self, record: logging.LogRecord) -> str:
        original = super().format(record)
        return sanitize_message(original)


def setup_logging(debug: bool = False) -> logging.Logger:
    """Configures application-wide structured logger."""
    level = logging.DEBUG if debug else logging.INFO

    logger = logging.getLogger("enterprise_rag")
    logger.setLevel(level)

    # Avoid duplicate handlers if reconfigured
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(level)
        formatter = SanitizingFormatter(
            fmt="%(asctime)s [%(levelname)s] [%(name)s] %(filename)s:%(lineno)d - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    return logger


logger = setup_logging()
