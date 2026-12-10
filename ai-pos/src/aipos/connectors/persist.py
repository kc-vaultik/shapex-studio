"""Run configured connectors and store only facts they actually returned."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from aipos.connectors.base import ConnectorResult, FactDraft
from aipos.connectors.cloudflare import CloudflareConnector
from aipos.connectors.files import FileLedgerConnector
from aipos.connectors.github import GitHubAppConnector, GitHubConnector
from aipos.connectors.google_workspace import GoogleConnector
from aipos.connectors.http_probe import HttpProbeConnector
from aipos.connectors.polar_read import PolarConnector
from aipos.connectors.stripe_read import StripeConnector
from aipos.ledger.orm import ConnectorRun, LedgerEntry, Venture

CONNECTORS = {
    "github": GitHubConnector(),
    "http": HttpProbeConnector(),
    "stripe": StripeConnector(),
    "google": GoogleConnector(),
    "files": FileLedgerConnector(),
    "polar": PolarConnector(),
    "cloudflare": CloudflareConnector(),
    "github_app": GitHubAppConnector(),
}


def connector_specs(config: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    raw = config or {}
    specs: dict[str, dict[str, Any]] = {}
    github = raw.get("github")
    specs["github"] = github if isinstance(github, dict) else {}
    http = raw.get("http")
    specs["http"] = http if isinstance(http, dict) else {}
    stripe = raw.get("stripe")
    specs["stripe"] = stripe if isinstance(stripe, dict) else {}
    google: dict[str, Any] = {}
    if isinstance(raw.get("gmail"), dict):
        google["gmail"] = raw["gmail"]
    if isinstance(raw.get("sheets"), dict):
        google["sheets"] = raw["sheets"]
    specs["google"] = google
    files = raw.get("files")
    specs["files"] = files if isinstance(files, dict) else {}
    for name in ("polar", "cloudflare", "github_app"):
        value = raw.get(name)
        specs[name] = value if isinstance(value, dict) else {}
    return specs


async def ingest_venture(
    session: AsyncSession, venture: Venture, settings: object
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for name, connector in CONNECTORS.items():
        spec = connector_specs(venture.connector_config).get(name, {})
        applies = getattr(connector, "applies", None)
        if callable(applies) and not applies(spec):
            continue
        try:
            result = await connector.collect(settings, spec)
        except Exception as exc:
            result = ConnectorResult("error", str(exc), [])
        if result.status == "ok":
            for fact in result.facts:
                _write_fact(session, venture.id, fact)
        session.add(
            ConnectorRun(
                venture_id=venture.id,
                connector=name,
                status=result.status,
                detail=result.detail,
                fact_count=len(result.facts) if result.status == "ok" else 0,
            )
        )
        reports.append(
            {
                "connector": name,
                "status": result.status,
                "detail": result.detail,
                "facts": len(result.facts),
            }
        )
    return reports


def _write_fact(session: AsyncSession, venture_id: UUID, fact: FactDraft) -> None:
    session.add(
        LedgerEntry(
            venture_id=venture_id,
            metric=fact.metric,
            value=fact.value,
            unit=fact.unit,
            source=fact.source,
            fetched_at=fact.fetched_at,
            method=fact.method,
            confidence=fact.confidence,
        )
    )
