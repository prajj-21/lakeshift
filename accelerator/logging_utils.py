"""Structured JSON logging with defence-in-depth secret redaction.

Every log record is emitted as one JSON line. Two layers stop secrets leaking:
1. Extra fields whose key looks sensitive are replaced with ``***REDACTED***``.
2. The rendered message is scanned for ``password=...``/``token=...``-style
   pairs and bearer tokens, which are masked as well.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import datetime, timezone

SENSITIVE_KEYS = re.compile(r"(pass(word)?|pwd|secret|token|api[_-]?key|credential|private[_-]?key)", re.I)
INLINE_SECRET = re.compile(
    r"(?i)\b(password|pwd|secret|token|api[_-]?key)\s*[=:]\s*(['\"]?)[^\s'\",;]+\2"
)
BEARER = re.compile(r"(?i)\b(bearer|dapi)[\s-]?[A-Za-z0-9._\-]{8,}")
REDACTED = "***REDACTED***"

_RESERVED = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}


def redact_text(text: str) -> str:
    text = INLINE_SECRET.sub(lambda m: f"{m.group(1)}={REDACTED}", text)
    return BEARER.sub(REDACTED, text)


def redact_mapping(data: dict) -> dict:
    clean = {}
    for key, value in data.items():
        if SENSITIVE_KEYS.search(str(key)):
            clean[key] = REDACTED
        elif isinstance(value, dict):
            clean[key] = redact_mapping(value)
        elif isinstance(value, str):
            clean[key] = redact_text(value)
        else:
            clean[key] = value
    return clean


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": redact_text(record.getMessage()),
        }
        extras = {k: v for k, v in record.__dict__.items() if k not in _RESERVED}
        if extras:
            payload.update(redact_mapping(extras))
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


_configured = False


def get_logger(name: str, level: str | None = None) -> logging.Logger:
    global _configured
    if not _configured:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(JsonFormatter())
        root = logging.getLogger("lakeshift")
        root.handlers[:] = [handler]
        root.setLevel((level or os.getenv("LS_LOG_LEVEL", "INFO")).upper())
        root.propagate = False
        _configured = True
    return logging.getLogger(f"lakeshift.{name}")
