"""Local CSV or JSON ledger files. Missing paths produce no numbers."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from aipos.connectors.base import ConnectorResult
from aipos.connectors.tabular import facts_from_rows, rows_from_csv
from aipos.errors import DomainError


class FileLedgerConnector:
    name = "files"

    def configured(self, settings: object, spec: dict[str, object]) -> bool:
        paths = spec.get("paths")
        return isinstance(paths, list) and any(
            isinstance(item, str) and item.strip() for item in paths
        )

    async def collect(self, settings: object, spec: dict[str, object]) -> ConnectorResult:
        if not self.configured(settings, spec):
            return ConnectorResult("not_connected", "no ledger file path configured", [])
        facts = []
        notes: list[str] = []
        for raw in spec.get("paths", []):
            if not isinstance(raw, str):
                continue
            path = Path(raw)
            if not path.exists():
                notes.append(f"missing {raw}")
                continue
            files = (
                [path] if path.is_file() else list(path.rglob("*.csv")) + list(path.rglob("*.json"))
            )
            ingestible = [item for item in files if item.suffix.lower() in {".csv", ".json"}]
            if not ingestible:
                notes.append(f"no csv or json ledger under {raw}")
                continue
            for item in ingestible:
                try:
                    facts.extend(_read(item))
                except DomainError as exc:
                    notes.append(f"{item.name}: {exc.message}")
        if not facts and notes:
            return ConnectorResult("not_connected", "; ".join(notes), [])
        return ConnectorResult("ok", "; ".join(notes) or f"{len(facts)} facts", facts)


def _read(path: Path):
    fetched = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
    source = str(path)
    if path.suffix.lower() == ".csv":
        rows = rows_from_csv(path.read_text(encoding="utf-8"))
        return facts_from_rows(
            rows, source=source, method="csv_file", fetched_at=fetched, confidence=Decimal("0.9")
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = (
        payload
        if isinstance(payload, list)
        else payload.get("rows")
        if isinstance(payload, dict)
        else None
    )
    if not isinstance(rows, list):
        raise DomainError("INGEST_INVALID", "json ledger needs a list of rows", status=422)
    return facts_from_rows(
        rows, source=source, method="json_file", fetched_at=fetched, confidence=Decimal("0.9")
    )
