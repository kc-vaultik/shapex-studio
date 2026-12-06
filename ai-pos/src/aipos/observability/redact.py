"""Redact secrets before they reach logs, spans, or stored payloads."""

import re
from typing import Any

_PATTERNS = (
    re.compile(r"Bearer\s+[A-Za-z0-9._\-+/=]+", re.IGNORECASE),
    re.compile(r"sk-[A-Za-z0-9]{8,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*\S+"),
)
_DROP_KEYS = {
    "authorization",
    "proxy-authorization",
    "api_key",
    "apikey",
    "x-api-key",
    "secret",
    "password",
}


def redact(value: str) -> str:
    cleaned = value
    for pattern in _PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in _DROP_KEYS:
                cleaned[str(key)] = "[REDACTED]"
            else:
                cleaned[str(key)] = redact_obj(item)
        return cleaned
    if isinstance(value, list):
        return [redact_obj(item) for item in value]
    return value
