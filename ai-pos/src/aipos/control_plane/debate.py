"""Scale-vs-kill debate. Interface only until days 31–60.

Debate agents stay read-only with respect to money and stage. The synthesis
node, when it exists, may recommend only inside a FeasibleSet.
"""

from typing import Protocol

from contracts.budget import FeasibleSet
from contracts.enums import Recommendation


class DebatePort(Protocol):
    async def scale_case(self, claim_ids: list[str]) -> dict[str, str]: ...

    async def kill_case(self, claim_ids: list[str]) -> dict[str, str]: ...

    async def synthesize(
        self, scale: dict[str, str], kill: dict[str, str], feasible: FeasibleSet
    ) -> Recommendation: ...


class DebateNotImplemented:
    async def scale_case(self, claim_ids: list[str]) -> dict[str, str]:
        raise NotImplementedError("weekly scale/kill debate is a days 31-60 hook")

    async def kill_case(self, claim_ids: list[str]) -> dict[str, str]:
        raise NotImplementedError("weekly scale/kill debate is a days 31-60 hook")

    async def synthesize(
        self, scale: dict[str, str], kill: dict[str, str], feasible: FeasibleSet
    ) -> Recommendation:
        raise NotImplementedError("weekly scale/kill debate is a days 31-60 hook")
