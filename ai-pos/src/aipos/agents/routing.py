"""Smallest-first model choice. Attempt 0 uses index 0; later attempts escalate one step."""

from aipos.agents.registry import MODEL_ALLOWLIST


def allowlist_from_env(raw: str | None, *, live: bool) -> tuple[str, ...]:
    if raw:
        names = tuple(part.strip() for part in raw.split(",") if part.strip())
        if names:
            return names
    if live:
        return ("claude-haiku-4-5", "claude-sonnet-4-5")
    return MODEL_ALLOWLIST


def model_for_attempt(allowlist: tuple[str, ...], attempt: int) -> str:
    if not allowlist:
        raise ValueError("model allowlist is empty")
    if attempt < 0:
        raise ValueError("attempt must be >= 0")
    index = min(attempt, len(allowlist) - 1)
    return allowlist[index]
