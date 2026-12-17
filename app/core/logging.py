"""Structured logging with secret redaction."""

import logging
import re
import sys

_SENSITIVE_PATTERN = re.compile(
    r"(?i)(api[_-]?key|secret|token|authorization|password)\s*[:=]\s*[^\s,;]+"
)


class RedactingFilter(logging.Filter):
    """Redact potential secrets and credentials from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _SENSITIVE_PATTERN.sub(r"\1=[REDACTED]", record.msg)
        if record.args:
            redacted_args = []
            for arg in record.args:
                if isinstance(arg, str):
                    redacted_args.append(_SENSITIVE_PATTERN.sub(r"\1=[REDACTED]", arg))
                else:
                    redacted_args.append(arg)
            record.args = tuple(redacted_args)
        return True


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure application logger with redaction filter."""
    logger = logging.getLogger("ai_interviewer")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )
        handler.setFormatter(formatter)
        handler.addFilter(RedactingFilter())
        logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return logger


logger = configure_logging()
