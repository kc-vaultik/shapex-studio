"""Optional Temporal client. Unimplemented on purpose.

LangGraph plus the Postgres checkpointer is the control plane. Temporal is only
a later escape hatch for multi-day waits that should not occupy a worker.
"""

from typing import Protocol


class TemporalApprovalPort(Protocol):
    async def start_approval(self, card: dict[str, object]) -> str: ...


class TemporalNotImplemented:
    async def start_approval(self, card: dict[str, object]) -> str:
        raise NotImplementedError("Temporal is a days 61-90 hook and is not a v1 dependency")
