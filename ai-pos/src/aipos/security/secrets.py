"""Load the operator API key without writing it to logs or traces."""

import hmac

from aipos.config import Settings


def api_key_matches(presented: str, settings: Settings) -> bool:
    candidate = presented.strip()
    expected = settings.api_key
    if not candidate or not expected:
        return False
    if len(candidate) != len(expected):
        return False
    return hmac.compare_digest(candidate, expected)
