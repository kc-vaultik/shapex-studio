"""Checkpoint forks for what-if threads. Days 61–90. Not a CrewAI dependency."""

from typing import Protocol


class CheckpointFork(Protocol):
    async def fork(self, thread_id: str, *, fork_label: str) -> str: ...


class ForkNotImplemented:
    async def fork(self, thread_id: str, *, fork_label: str) -> str:
        raise NotImplementedError("what-if checkpoint forks are a days 61-90 hook")
