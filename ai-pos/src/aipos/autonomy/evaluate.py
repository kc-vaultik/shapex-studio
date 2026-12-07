"""Compare ledger facts to pre-registered kill criteria. The model does not do this math."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from aipos.ledger.orm import KillCriterion, LedgerEntry

_NUMBER = re.compile(r"(-?\d+(?:\.\d+)?)")
STALE_AFTER = timedelta(days=21)


@dataclass(frozen=True, slots=True)
class CriterionResult:
    criterion_id: str
    threshold: str
    status: str
    metric: str | None
    value: str | None
    detail: str


def evaluate_criteria(
    criteria: list[KillCriterion],
    metrics: list[LedgerEntry],
    *,
    now: datetime | None = None,
) -> list[CriterionResult]:
    clock = now or datetime.now(UTC)
    latest: dict[str, LedgerEntry] = {}
    for row in metrics:
        current = latest.get(row.metric)
        if current is None or row.fetched_at > current.fetched_at:
            latest[row.metric] = row
    results: list[CriterionResult] = []
    for criterion in criteria:
        if criterion.status != "active":
            continue
        metric_name = criterion.ledger_selector.removeprefix("metrics.")
        row = latest.get(metric_name)
        target = _number(criterion.threshold)
        if row is None or target is None:
            results.append(
                CriterionResult(
                    str(criterion.id),
                    criterion.threshold,
                    "unevaluable",
                    metric_name if row is None else row.metric,
                    None if row is None else str(row.value),
                    "missing metric" if row is None else "threshold is not numeric",
                )
            )
            continue
        stale = clock - row.fetched_at > STALE_AFTER
        over_deadline = clock > criterion.deadline
        reached = _reached(criterion.measurement_method, Decimal(row.value), target)
        if stale:
            status = "stale"
        elif over_deadline and not reached:
            status = "triggered"
        elif reached:
            status = "met"
        else:
            status = "open"
        results.append(
            CriterionResult(
                str(criterion.id),
                criterion.threshold,
                status,
                row.metric,
                str(row.value),
                f"deadline {'passed' if over_deadline else 'open'}",
            )
        )
    return results


def _number(text: str) -> Decimal | None:
    match = _NUMBER.search(text)
    if match is None:
        return None
    return Decimal(match.group(1))


def _reached(method: str, value: Decimal, target: Decimal) -> bool:
    if method in {"max", "below", "at_most"}:
        return value <= target
    return value >= target
