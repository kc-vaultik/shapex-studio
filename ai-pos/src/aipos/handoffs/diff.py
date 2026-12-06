"""Canonical hashes and a structural diff for handoff.{from}.{to} events."""

import hashlib
import json
from typing import Any


def canonical(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))


def payload_hash(payload: object) -> str:
    return hashlib.sha256(canonical(payload).encode()).hexdigest()


def diff_payloads(sent: object, received: object) -> list[dict[str, Any]]:
    if not isinstance(sent, dict):
        return [{"path": "$", "sent": sent, "received": received}]
    received_dict = received if isinstance(received, dict) else {}
    changes: list[dict[str, Any]] = []
    keys = sorted(set(sent) | set(received_dict))
    for key in keys:
        left = sent.get(key, "<missing>")
        right = received_dict.get(key, "<missing>") if isinstance(received, dict) else "<rejected>"
        if canonical(left) != canonical(right):
            changes.append({"path": key, "sent": left, "received": right})
    if received is None:
        changes.append({"path": "$", "sent": "payload", "received": None})
    return changes
