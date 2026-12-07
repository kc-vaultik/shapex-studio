"""Connector results. A missing credential is `not_connected` and writes no facts."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True, slots=True)
class FactDraft:
    metric: str
    value: Decimal
    unit: str
    source: str
    method: str
    confidence: Decimal
    fetched_at: datetime


@dataclass(frozen=True, slots=True)
class ConnectorResult:
    status: str
    detail: str
    facts: list[FactDraft] = field(default_factory=list)


class Connector(Protocol):
    name: str

    def configured(self, settings: object, spec: dict[str, object]) -> bool: ...

    async def collect(self, settings: object, spec: dict[str, object]) -> ConnectorResult: ...
