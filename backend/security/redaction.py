"""Structured logging with automatic secret redaction and log rotation."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Telegram bot tokens: 123456789:AAH...
    (re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{25,60}\b"), "[REDACTED_TELEGRAM_TOKEN]"),
    # Bearer tokens / JWTs
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{12,}"), r"\1[REDACTED_TOKEN]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED_JWT]"),
    # Generic key=value secrets
    (
        re.compile(
            r"(?i)((?:password|passwd|secret|token|api[_-]?key|cvv|pin|otp|authorization)\s*[=:]\s*['\"]?)([^'\"\s,;}{]+)"
        ),
        r"\1[REDACTED]",
    ),
    # Payment card PANs (13-19 digits with optional spaces/hyphens)
    (re.compile(r"\b(?:\d[ -]*?){13,19}\b"), "[REDACTED_CARD]"),
]


def redact_text(text: str) -> str:
    """Scrub sensitive tokens, credentials, OTPs, and card numbers from any text."""
    result = text
    for pattern, repl in _SECRET_PATTERNS:
        result = pattern.sub(repl, result)
    return result


def redact_mapping(data: Any) -> Any:
    """Recursively redact sensitive keys and string values in structured payloads."""
    sensitive_keys = {
        "password",
        "passwd",
        "secret",
        "token",
        "bot_token",
        "api_token",
        "authorization",
        "cookie",
        "set-cookie",
        "cvv",
        "pin",
        "otp",
        "card_number",
    }
    if isinstance(data, dict):
        cleaned = {}
        for k, v in data.items():
            if str(k).lower() in sensitive_keys:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_mapping(v)
        return cleaned
    if isinstance(data, list):
        return [redact_mapping(item) for item in data]
    if isinstance(data, str):
        return redact_text(data)
    return data


class RedactingJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = redact_text(record.getMessage())
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": message,
        }
        if record.exc_info:
            payload["exc"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(log_dir: Path, level: int = logging.INFO) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("cinesniper")
    root.setLevel(level)
    root.handlers.clear()
    root.propagate = False

    formatter = RedactingJsonFormatter()

    file_handler = RotatingFileHandler(
        log_dir / "cinesniper.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    root.addHandler(file_handler)
    root.addHandler(stream_handler)

    # Silence noisy third-party loggers
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    return root
