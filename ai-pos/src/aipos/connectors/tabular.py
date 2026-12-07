"""CSV and JSON rows the operator or a webhook already fetched. Source and time are required."""

import csv
import io
from datetime import datetime
from decimal import Decimal

from aipos.connectors.base import FactDraft
from aipos.errors import DomainError


def facts_from_rows(
    rows: list[dict[str, object]],
    *,
    source: str,
    method: str,
    fetched_at: datetime,
    confidence: Decimal,
) -> list[FactDraft]:
    if not source.strip():
        raise DomainError("INGEST_INVALID", "source is required", status=422)
    if fetched_at.tzinfo is None:
        raise DomainError("INGEST_INVALID", "fetched_at must be timezone-aware", status=422)
    facts: list[FactDraft] = []
    for row in rows:
        metric = row.get("metric")
        if not isinstance(metric, str) or not metric.strip():
            raise DomainError("INGEST_INVALID", "each row needs a metric", status=422)
        if row.get("value") is None or row.get("value") == "":
            raise DomainError("INGEST_INVALID", f"{metric} is missing value", status=422)
        unit = row.get("unit")
        facts.append(
            FactDraft(
                metric=metric.strip(),
                value=Decimal(str(row["value"])),
                unit=str(unit).strip() if isinstance(unit, str) and unit.strip() else "count",
                source=source.strip(),
                method=method,
                confidence=confidence,
                fetched_at=fetched_at,
            )
        )
    return facts


def rows_from_csv(text: str) -> list[dict[str, object]]:
    reader = csv.DictReader(io.StringIO(text))
    if (
        reader.fieldnames is None
        or "metric" not in reader.fieldnames
        or "value" not in reader.fieldnames
    ):
        raise DomainError("INGEST_INVALID", "CSV needs metric and value columns", status=422)
    return [dict(row) for row in reader]
