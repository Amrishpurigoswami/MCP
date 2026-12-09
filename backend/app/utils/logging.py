"""Structured logging with automatic secret redaction."""

import logging
import re
from typing import Iterable

_TOKEN_PATTERNS = [
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    re.compile(r"(gh[pousr]_[0-9A-Za-z]{20,})"),
    re.compile(r"(github_pat_[0-9A-Za-z_]{20,})"),
    re.compile(r"(Bearer\s+)[^\s\"']+", re.IGNORECASE),
]


class SecretRedactingFilter(logging.Filter):
    """Mask configured secret values and common token patterns in log records."""

    def __init__(self, secrets: Iterable[str] | None = None) -> None:
        super().__init__()
        self._secrets: list[str] = [s for s in (secrets or []) if s]

    def set_secrets(self, secrets: Iterable[str]) -> None:
        """Update the list of secret strings to redact."""
        self._secrets = [s for s in secrets if s]

    def redact(self, text: str) -> str:
        """Return text with known secrets and token patterns masked."""
        result = text
        for secret in self._secrets:
            if secret in result:
                result = result.replace(secret, "***REDACTED***")
        for pattern in _TOKEN_PATTERNS:
            if pattern.groups == 1 and "Bearer" in pattern.pattern:
                result = pattern.sub(r"\1***REDACTED***", result)
            else:
                result = pattern.sub("***REDACTED***", result)
        return result

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.redact(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self.redact(arg) if isinstance(arg, str) else arg for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: self.redact(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


_redacting_filter = SecretRedactingFilter()


def setup_logging(level: str = "INFO", secrets: Iterable[str] | None = None) -> None:
    """Configure application logging with secret redaction."""
    if secrets is not None:
        _redacting_filter.set_secrets(secrets)

    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    if not root_logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)

    for handler in root_logger.handlers:
        if _redacting_filter not in handler.filters:
            handler.addFilter(_redacting_filter)


def get_logger(name: str) -> logging.Logger:
    """Return a logger instance with the global redacting filter active."""
    return logging.getLogger(name)
