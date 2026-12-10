"""Import the discovery registry.

Null budgets become an explicit zero cap (unset: nothing can be spent until an
approved raise). Proposed goals and kill criteria stay drafts. Null metric
values are skipped. Nothing is filled in.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.errors import DomainError
from aipos.ledger.orm import (
    BudgetAccount,
    KillCriterion,
    LedgerEntry,
    SharedMemoryItem,
    StageHistory,
    Venture,
)
from aipos.ledger.seed import OPERATOR_ID
from contracts.enums import VentureType

ZERO = Decimal("0")
KINDS = ("usd", "cash_cents", "operator_hours", "tokens")
VENTURE_TYPES = frozenset(item.value for item in VentureType)


def parse_registry(text: str) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise DomainError(
            "REGISTRY_INVALID", "registry YAML could not be parsed", status=422
        ) from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("ventures"), list):
        raise DomainError("REGISTRY_INVALID", "registry needs a ventures list", status=422)
    version = raw.get("schema_version", 1)
    if version != 1:
        raise DomainError(
            "REGISTRY_VERSION", f"schema_version {version} is not supported", status=422
        )
    return raw


async def import_registry(session: AsyncSession, document: dict[str, Any]) -> dict[str, Any]:
    created: list[str] = []
    updated: list[str] = []
    for raw in document["ventures"]:
        if not isinstance(raw, dict):
            raise DomainError("REGISTRY_INVALID", "each venture must be a mapping", status=422)
        slug = raw.get("slug")
        name = raw.get("name")
        if not isinstance(slug, str) or not slug.strip():
            raise DomainError("REGISTRY_INVALID", "each venture needs a slug", status=422)
        if not isinstance(name, str) or not name.strip():
            raise DomainError("REGISTRY_INVALID", f"{slug} needs a name", status=422)
        venture_type = raw.get("venture_type")
        if not isinstance(venture_type, str) or venture_type.strip() not in VENTURE_TYPES:
            raise DomainError(
                "REGISTRY_INVALID", f"{slug} venture_type is not supported", status=422
            )
        thesis = raw.get("thesis") if isinstance(raw.get("thesis"), str) else ""
        if not thesis.strip():
            raise DomainError("REGISTRY_INVALID", f"{slug} needs a thesis", status=422)
        existing = (
            await session.execute(select(Venture).where(Venture.slug == slug.strip()))
        ).scalar_one_or_none()
        if existing is None:
            venture = Venture(
                slug=slug.strip(),
                name=name.strip(),
                venture_type=venture_type.strip(),
                bucket=_bucket(raw.get("bucket")),
                stage=_stage(raw.get("stage")),
                status=_status(raw),
                thesis=thesis.strip(),
                priority=int(raw["priority"]) if isinstance(raw.get("priority"), int) else 0,
                cadence=_cadence(raw),
                llm_cost_cap_usd=None,
                connector_config=_connectors(raw),
                discovery=_discovery(raw),
                operator_id=OPERATOR_ID,
            )
            session.add(venture)
            await session.flush()
            _budgets(session, venture.id, raw.get("budgets"))
            session.add(
                StageHistory(
                    venture_id=venture.id,
                    from_stage="none",
                    to_stage=venture.stage,
                    reason="registry import",
                    actor="operator",
                )
            )
            created.append(venture.slug or slug)
        else:
            venture = existing
            venture.name = name.strip()
            venture.thesis = thesis.strip()
            venture.venture_type = venture_type.strip()
            venture.bucket = _bucket(raw.get("bucket"))
            venture.stage = _stage(raw.get("stage"))
            venture.status = _status(raw)
            venture.cadence = _cadence(raw)
            config = _connectors(raw)
            discovery = _discovery(raw)
            _keep_operator_repo(venture, raw, config, discovery)
            venture.connector_config = config
            venture.discovery = discovery
            if isinstance(raw.get("priority"), int):
                venture.priority = raw["priority"]
            updated.append(venture.slug or slug)
        await _drafts(session, venture, raw)
        await _metrics(session, venture.id, raw)
    return {
        "schema_version": document.get("schema_version", 1),
        "created": created,
        "updated": updated,
    }


def _bucket(value: object) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise DomainError("REGISTRY_INVALID", "bucket must be a string or null", status=422)
    return value


def _stage(value: object) -> str:
    if value is None:
        return "idea"
    if not isinstance(value, str):
        raise DomainError("REGISTRY_INVALID", "stage must be a string", status=422)
    return value


def _status(raw: dict[str, Any]) -> str:
    status = raw.get("status")
    if status in {"active", "hold", "blocked", "terminal"}:
        return str(status)
    return "hold"


def _cadence(raw: dict[str, Any]) -> str:
    cadence = raw.get("cadence")
    if cadence in {"daily", "weekly", "off"}:
        return str(cadence)
    return "off"


def _budgets(session: AsyncSession, venture_id: object, raw: object) -> None:
    """Null or missing amounts are an explicit zero cap. A number is stored as given."""
    amounts = raw if isinstance(raw, dict) else {}
    for kind in KINDS:
        value = amounts.get(kind)
        cap = ZERO if value is None else Decimal(str(value))
        if cap < 0:
            raise DomainError("REGISTRY_INVALID", f"{kind} cap cannot be negative", status=422)
        session.add(
            BudgetAccount(
                venture_id=venture_id,
                kind=kind,
                cap_amount=cap,
                committed_amount=ZERO,
                reserved_amount=ZERO,
            )
        )


async def _drafts(session: AsyncSession, venture: Venture, raw: dict[str, Any]) -> None:
    goal = raw.get("goal")
    if (
        isinstance(goal, dict)
        and isinstance(goal.get("statement"), str)
        and goal["statement"].strip()
    ):
        existing = (
            (
                await session.execute(
                    select(SharedMemoryItem).where(
                        SharedMemoryItem.venture_id == venture.id,
                        SharedMemoryItem.kind == "goal_draft",
                    )
                )
            )
            .scalars()
            .first()
        )
        body = {"text": goal["statement"].strip(), "proposed": bool(goal.get("proposed", True))}
        if existing is None:
            session.add(SharedMemoryItem(venture_id=venture.id, kind="goal_draft", body=body))
        else:
            existing.body = body
    criterion = raw.get("kill_criterion")
    if not isinstance(criterion, dict):
        return
    threshold = criterion.get("threshold")
    measurement = (
        criterion.get("measurement") if isinstance(criterion.get("measurement"), dict) else None
    )
    deadline = criterion.get("deadline")
    owner = criterion.get("owner_role")
    if not isinstance(threshold, str) or not threshold.strip():
        return
    if (
        measurement is None
        or not measurement.get("method")
        or not measurement.get("ledger_selector")
    ):
        return
    if not isinstance(deadline, str) or not deadline.strip():
        return
    if owner not in {"verifier", "data_layer", "operator"}:
        raise DomainError(
            "REGISTRY_INVALID", f"{venture.slug} kill owner_role is not allowed", status=422
        )
    already = (
        await session.execute(
            select(KillCriterion).where(
                KillCriterion.venture_id == venture.id,
                KillCriterion.threshold == threshold.strip(),
            )
        )
    ).scalar_one_or_none()
    status = "proposed" if criterion.get("proposed", True) else "active"
    parsed_deadline = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
    if already is None:
        session.add(
            KillCriterion(
                venture_id=venture.id,
                threshold=threshold.strip(),
                measurement_method=str(measurement["method"]).strip(),
                ledger_selector=str(measurement["ledger_selector"]).strip(),
                deadline=parsed_deadline,
                owner_role=str(owner),
                status=status,
            )
        )
    elif already.status == "proposed":
        already.deadline = parsed_deadline
        already.owner_role = str(owner)
        already.measurement_method = str(measurement["method"]).strip()
        already.ledger_selector = str(measurement["ledger_selector"]).strip()


async def _metrics(session: AsyncSession, venture_id: object, raw: dict[str, Any]) -> None:
    discovery = raw.get("discovery") if isinstance(raw.get("discovery"), dict) else {}
    rows = discovery.get("metrics") if isinstance(discovery.get("metrics"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("value") is None or row.get("confidence") is None:
            continue
        source = row.get("source")
        method = row.get("method")
        fetched = row.get("fetched_at")
        metric = row.get("metric")
        if not all(
            isinstance(item, str) and item.strip() for item in (source, method, fetched, metric)
        ):
            continue
        fetched_at = datetime.fromisoformat(str(fetched).replace("Z", "+00:00"))
        already = (
            await session.execute(
                select(LedgerEntry).where(
                    LedgerEntry.venture_id == venture_id,
                    LedgerEntry.metric == str(metric).strip(),
                    LedgerEntry.source == str(source).strip(),
                    LedgerEntry.fetched_at == fetched_at,
                )
            )
        ).scalar_one_or_none()
        if already is not None:
            continue
        session.add(
            LedgerEntry(
                venture_id=venture_id,
                metric=str(metric).strip(),
                value=Decimal(str(row["value"])),
                unit=str(row.get("unit") or "count"),
                source=str(source).strip(),
                fetched_at=fetched_at,
                method=str(method).strip(),
                confidence=Decimal(str(row["confidence"])),
            )
        )


def github_repo_slug(value: str) -> str | None:
    """owner/repo from a GitHub URL or an owner/repo slug. Anything else is rejected."""
    text = value.strip().removesuffix(".git")
    if not text:
        return None
    if "://" not in text and text.count("/") == 1:
        owner, repo = text.split("/", 1)
        if owner and repo and "/" not in repo:
            return f"{owner}/{repo}"
        return None
    parsed = urlparse(text)
    if parsed.netloc != "github.com":
        return None
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        return None
    if parts[1] in {"pull", "issues", "blob", "tree", "commit"}:
        return None
    return f"{parts[0]}/{parts[1]}"


def _connectors(raw: dict[str, Any]) -> dict[str, Any]:
    config: dict[str, Any] = {}
    repos: list[str] = []
    for item in raw.get("repos") or []:
        if not isinstance(item, str):
            continue
        slug = github_repo_slug(item)
        if slug and slug not in repos:
            repos.append(slug)
    repo_url = raw.get("repo_url")
    if isinstance(repo_url, str) and repo_url.strip():
        slug = github_repo_slug(repo_url)
        if slug is None:
            raise DomainError(
                "REGISTRY_INVALID",
                f"{raw.get('slug')} repo_url must be a GitHub repository",
                status=422,
            )
        if slug not in repos:
            repos.append(slug)
    sources = []
    discovery = raw.get("discovery") if isinstance(raw.get("discovery"), dict) else {}
    if isinstance(discovery.get("data_sources"), list):
        sources = discovery["data_sources"]
    source_names = [str(item.get("name", "")).lower() for item in sources if isinstance(item, dict)]
    wants_github = (
        bool(repos) or "repo_url" in raw or any("github" in name for name in source_names)
    )
    if wants_github:
        config["github"] = {"repos": repos}
    urls: list[str] = []
    url_field = raw.get("urls")
    if isinstance(url_field, dict):
        production = url_field.get("production")
        if isinstance(production, list):
            urls.extend(
                str(item)
                for item in production
                if isinstance(item, str) and item.startswith("http")
            )
        elif isinstance(production, str) and production.startswith("http"):
            urls.append(production)
    if urls:
        config["http"] = {"urls": urls}
    if any("stripe" in name for name in source_names):
        config["stripe"] = {"enabled": True}
    if any("polar" in name for name in source_names):
        config["polar"] = {"enabled": True}
    if any("cloudflare" in name for name in source_names):
        config["cloudflare"] = {"enabled": True}
    if any("github app" in name for name in source_names):
        config["github_app"] = {"enabled": True}
    paths = [str(item) for item in (raw.get("local_paths") or []) if isinstance(item, str)]
    file_sources = [
        item
        for item in sources
        if isinstance(item, dict) and "log" in str(item.get("name", "")).lower()
    ]
    for item in file_sources:
        detail = item.get("detail")
        if isinstance(detail, str) and detail.startswith("/"):
            paths.append(detail.split()[0])
    if paths:
        config["files"] = {"paths": paths}
    sheets = [
        item
        for item in sources
        if isinstance(item, dict) and "spreadsheet" in str(item.get("detail", ""))
    ]
    if sheets:
        config["sheets_refs"] = [str(item.get("detail")) for item in sheets]
    return config


def _discovery(raw: dict[str, Any]) -> dict[str, Any]:
    keep = (
        "discovery",
        "goal",
        "include_in_portfolio",
        "include_in_portfolio_reason",
        "stage_inferred",
        "status_note",
        "classification",
        "kind",
        "local_paths",
        "repos",
        "urls",
        "repo_url",
        "name_notes",
        "budget_note",
        "kill_criterion",
    )
    kept = {key: raw[key] for key in keep if key in raw}
    budgets = raw.get("budgets")
    if isinstance(budgets, dict) and isinstance(budgets.get("budget_note"), str):
        kept["budget_note"] = budgets["budget_note"]
    return kept


def _keep_operator_repo(
    existing: Venture, raw: dict[str, Any], config: dict[str, Any], discovery: dict[str, Any]
) -> None:
    """An empty registry repo does not wipe a URL the operator already saved."""
    incoming = config.get("github") if isinstance(config.get("github"), dict) else {}
    incoming_repos = incoming.get("repos") if isinstance(incoming, dict) else []
    yaml_url = raw.get("repo_url")
    if (isinstance(incoming_repos, list) and incoming_repos) or (
        isinstance(yaml_url, str) and yaml_url.strip()
    ):
        return
    old_config = existing.connector_config if isinstance(existing.connector_config, dict) else {}
    old_github = old_config.get("github") if isinstance(old_config.get("github"), dict) else {}
    old_repos = [
        item
        for item in (old_github.get("repos") or [])
        if isinstance(old_github, dict) and isinstance(item, str)
    ]
    old_discovery = existing.discovery if isinstance(existing.discovery, dict) else {}
    old_url = old_discovery.get("repo_url")
    if old_repos:
        github = dict(incoming) if isinstance(incoming, dict) else {}
        github["repos"] = old_repos
        config["github"] = github
    if isinstance(old_url, str) and old_url.strip():
        discovery["repo_url"] = old_url
