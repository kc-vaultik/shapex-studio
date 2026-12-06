"""Worker registry. Unknown agents cannot be invoked. Allow-lists are code, not prompt text."""

from dataclasses import dataclass
from decimal import Decimal

# Ordered smallest-first. Days 61–90 will escalate; v1 always uses index 0.
MODEL_ALLOWLIST: tuple[str, ...] = ("fake-small", "fake-medium", "fake-large")
MODEL_RANK: dict[str, int] = {name: index for index, name in enumerate(MODEL_ALLOWLIST)}


def select_model(allowlist: tuple[str, ...] | list[str]) -> str:
    """Smallest-model-that-passes is a days 61–90 feature. v1 uses index 0.

    The allow-list must already be ordered smallest-first.
    """
    names = list(allowlist)
    if not names:
        raise ValueError("model allowlist is empty")
    ranks = [MODEL_RANK[name] for name in names]
    if ranks != sorted(ranks):
        raise ValueError("model allowlist must be ordered smallest-first")
    return names[0]


@dataclass(frozen=True, slots=True)
class AgentSpec:
    name: str
    version: str
    role: str
    tools: frozenset[str]
    models: tuple[str, ...]
    max_usd_per_run: Decimal
    prompt_sha256: str


def _sha(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode()).hexdigest()


AGENTS: dict[str, AgentSpec] = {
    "research": AgentSpec(
        name="research",
        version="1",
        role="research",
        tools=frozenset({"ledger.read", "claims.read"}),
        models=MODEL_ALLOWLIST,
        max_usd_per_run=Decimal("1"),
        prompt_sha256=_sha("research-readonly-v1"),
    ),
    "builder": AgentSpec(
        name="builder",
        version="1",
        role="builder",
        tools=frozenset({"ledger.read", "artifact.write", "llm.complete"}),
        models=MODEL_ALLOWLIST,
        max_usd_per_run=Decimal("5"),
        prompt_sha256=_sha("builder-public-v1"),
    ),
    "verifier": AgentSpec(
        name="verifier",
        version="1",
        role="verifier",
        tools=frozenset({"ledger.read", "claims.read", "llm.complete"}),
        models=MODEL_ALLOWLIST,
        max_usd_per_run=Decimal("5"),
        prompt_sha256=_sha("verifier-refute-v1"),
    ),
    "control_plane": AgentSpec(
        name="control_plane",
        version="1",
        role="intake",
        tools=frozenset(
            {
                "ledger.read",
                "claims.read",
                "artifact.write",
                "llm.complete",
                "metered_work",
                "send_external_message",
                "spend_cash",
                "scale_venture",
                "kill_venture",
                "raise_budget",
                "record_directive",
                "set_priority",
                "set_goal",
                "set_unit_status",
            }
        ),
        models=MODEL_ALLOWLIST,
        max_usd_per_run=Decimal("50"),
        prompt_sha256=_sha("control-plane-v1"),
    ),
}
