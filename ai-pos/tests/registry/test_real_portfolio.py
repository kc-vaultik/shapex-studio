"""Owner portfolio: three live loops, explicit zero caps, drafts stay drafts."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select, text

from aipos.autonomy.scheduler import run_due
from aipos.config import load_settings
from aipos.connectors.cloudflare import CloudflareConnector
from aipos.connectors.files import FileLedgerConnector
from aipos.connectors.github import GitHubAppConnector, GitHubConnector
from aipos.connectors.polar_read import PolarConnector
from aipos.errors import DomainError
from aipos.gateway.policy import AgentIdentity, VentureContext, usd_estimate
from aipos.ledger.orm import BudgetAccount, KillCriterion, LedgerEntry, ScheduleRun, Venture
from aipos.runtime import AppRuntime

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = (ROOT / "ventures.yaml").read_text(encoding="utf-8")
ACTIVE = {"nyumba", "shapex-autotrader", "typedrail"}


async def _import(client: AsyncClient) -> None:
    response = await client.post("/registry/import", json={"yaml": REGISTRY})
    assert response.status_code == 200, response.text


async def _by_slug(runtime: AppRuntime) -> dict[str, Venture]:
    async with runtime.session_factory() as session:
        rows = (await session.execute(select(Venture))).scalars()
        return {row.slug: row for row in rows if row.slug}


async def test_registry_keeps_two_loops_and_explicit_zero_caps(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    await _import(client)
    ventures = await _by_slug(runtime)
    assert set(ventures) >= ACTIVE
    assert "overplay" not in ventures
    looping = {
        slug for slug, row in ventures.items() if row.status == "active" and row.cadence != "off"
    }
    assert looping == ACTIVE
    async with runtime.session_factory() as session:
        for row in ventures.values():
            account = (
                await session.execute(
                    select(BudgetAccount).where(
                        BudgetAccount.venture_id == row.id, BudgetAccount.kind == "usd"
                    )
                )
            ).scalar_one()
            assert Decimal(account.cap_amount) == 0
            if row.slug == "typedrail":
                assert row.bucket == "experiment"
            else:
                assert row.bucket is None
        nyumba = ventures["nyumba"]
        metrics = (
            (
                await session.execute(
                    select(LedgerEntry.metric).where(LedgerEntry.venture_id == nyumba.id)
                )
            )
            .scalars()
            .all()
        )
        assert "production_operator_rows" in metrics
        assert "paying_clients" not in metrics
        criteria = (
            (
                await session.execute(
                    select(KillCriterion).where(KillCriterion.venture_id == nyumba.id)
                )
            )
            .scalars()
            .all()
        )
        assert criteria and all(item.status == "proposed" for item in criteria)
        vaultik = ventures["vaultik"]
        vaultik_kills = (
            (
                await session.execute(
                    select(KillCriterion).where(KillCriterion.venture_id == vaultik.id)
                )
            )
            .scalars()
            .all()
        )
        assert vaultik_kills == []
        assert "kc-vaultik/dar-property-ops" in nyumba.connector_config["github"]["repos"]
        assert "https://nyumba.ai" in nyumba.connector_config["http"]["urls"]
        assert (
            "https://dar-property-ops-mvp.pages.dev" not in nyumba.connector_config["http"]["urls"]
        )
        assert ventures["options-engine"].cadence == "off"
        assert ventures["alot"].cadence == "off"
        assert ventures["bitloop"].cadence == "off"
        typedrail = ventures["typedrail"]
        assert typedrail.status == "active"
        assert typedrail.cadence == "daily"
        assert typedrail.bucket == "experiment"
        assert typedrail.connector_config["github"]["repos"] == []
        assert typedrail.connector_config["polar"]["enabled"] is True
        assert typedrail.connector_config["stripe"]["enabled"] is True
        assert typedrail.connector_config["cloudflare"]["enabled"] is True
        assert typedrail.connector_config["github_app"]["enabled"] is True
        rail_metrics = (
            (
                await session.execute(
                    select(LedgerEntry.metric).where(LedgerEntry.venture_id == typedrail.id)
                )
            )
            .scalars()
            .all()
        )
        assert rail_metrics == []
        rail_kills = (
            (
                await session.execute(
                    select(KillCriterion).where(KillCriterion.venture_id == typedrail.id)
                )
            )
            .scalars()
            .all()
        )
        assert len(rail_kills) == 1
        assert rail_kills[0].status == "proposed"
        assert rail_kills[0].deadline.astimezone(UTC).date().isoformat() == "2027-02-04"
        assert rail_kills[0].ledger_selector == "metrics.paying_customers"
        draft = (
            await session.execute(
                text(
                    "SELECT body->>'text' FROM shared_memory_items "
                    "WHERE venture_id = :id AND kind = 'goal_draft'"
                ),
                {"id": typedrail.id},
            )
        ).scalar_one()
        assert "2027-02-04" in draft
        assert "PROPOSED" in draft
        nyumba_cap = (
            await session.execute(
                select(BudgetAccount).where(
                    BudgetAccount.venture_id == nyumba.id, BudgetAccount.kind == "usd"
                )
            )
        ).scalar_one()
        nyumba_cap.cap_amount = Decimal("12")
        await session.commit()
    await _import(client)
    async with runtime.session_factory() as session:
        again = (
            (await session.execute(select(LedgerEntry).where(LedgerEntry.venture_id == nyumba.id)))
            .scalars()
            .all()
        )
        kills = (
            (
                await session.execute(
                    select(KillCriterion).where(KillCriterion.venture_id == nyumba.id)
                )
            )
            .scalars()
            .all()
        )
        cap = (
            await session.execute(
                select(BudgetAccount.cap_amount).where(
                    BudgetAccount.venture_id == nyumba.id, BudgetAccount.kind == "usd"
                )
            )
        ).scalar_one()
    assert len(again) == len(metrics)
    assert len(kills) == len(criteria)
    assert Decimal(cap) == Decimal("12")


async def test_zero_cap_blocks_spend_and_loops_skip_inactive(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    await _import(client)
    ventures = await _by_slug(runtime)
    nyumba = ventures["nyumba"]
    before = len(runtime.fake_model.calls)
    denied = await client.post(
        "/work-items",
        json={
            "venture_id": str(nyumba.id),
            "objective": "Buy a domain",
            "estimated_usd": "1",
            "estimated_tokens": 0,
            "public_acceptance_criteria": ["no charge without a cap"],
            "proposed_action": "spend_cash",
            "action_args": {"usd": "1"},
        },
    )
    assert denied.status_code == 409
    assert denied.json()["code"] == "BUDGET_EXCEEDED"
    reports = await run_due(runtime, now=datetime(2026, 12, 7, tzinfo=UTC))
    slugs = {item["slug"] for item in reports if item["loop"] != "allocation"}
    assert slugs == ACTIVE
    again = await run_due(runtime, now=datetime(2026, 12, 7, tzinfo=UTC))
    assert again == []
    async with runtime.session_factory() as session:
        scheduled = (
            await session.execute(select(ScheduleRun.venture_id, ScheduleRun.loop_name))
        ).all()
        options = ventures["options-engine"].id
        assert all(row[0] != options for row in scheduled)
        works = (
            await session.execute(
                text("SELECT count(*) FROM work_items WHERE venture_id = :id"), {"id": nyumba.id}
            )
        ).scalar_one()
        cap = (
            await session.execute(
                select(BudgetAccount.cap_amount).where(
                    BudgetAccount.venture_id == nyumba.id, BudgetAccount.kind == "usd"
                )
            )
        ).scalar_one()
    assert works == 0
    assert Decimal(cap) == 0
    assert len(runtime.fake_model.calls) == before


async def test_confirmed_kill_can_open_a_zero_dollar_interrupt(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    created = await client.post(
        "/registry/ventures",
        json={
            "name": "Third unit",
            "slug": "third-unit",
            "venture_type": "saas",
            "thesis": "Added later. Loop stays off until the operator turns it on.",
        },
    )
    assert created.status_code == 201, created.text
    ventures = await _by_slug(runtime)
    venture = ventures["third-unit"]
    assert venture.status == "hold"
    assert venture.cadence == "off"
    resumed = await client.post(f"/ventures/{venture.id}/status", json={"status": "active"})
    assert resumed.status_code == 200, resumed.text
    cadence = await client.post(f"/ventures/{venture.id}/cadence", json={"cadence": "daily"})
    assert cadence.status_code == 200, cadence.text
    deadline = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    criterion = await client.post(
        f"/ventures/{venture.id}/kill-criteria",
        json={
            "threshold": "5 paying customers",
            "measurement": {"method": "count", "ledger_selector": "metrics.paying_customers"},
            "deadline": deadline,
            "owner_role": "operator",
        },
    )
    assert criterion.status_code == 201, criterion.text
    ledger = await client.post(
        f"/ventures/{venture.id}/ledger-entries",
        json={
            "metric": "paying_customers",
            "value": "0",
            "unit": "count",
            "source": "operator",
            "fetched_at": datetime.now(UTC).isoformat(),
            "method": "manual",
            "confidence": "1",
        },
    )
    assert ledger.status_code == 201, ledger.text
    before = len(runtime.fake_model.calls)
    await run_due(runtime, now=datetime(2026, 12, 7, tzinfo=UTC))
    queued = await client.get("/console/approvals")
    pending = [
        row
        for row in queued.json()
        if row["venture_id"] == str(venture.id)
        and row["action_class"] == "kill_venture"
        and row["status"] == "pending"
    ]
    assert len(pending) == 1
    async with runtime.session_factory() as session:
        cap = (
            await session.execute(
                select(BudgetAccount.cap_amount).where(
                    BudgetAccount.venture_id == venture.id, BudgetAccount.kind == "usd"
                )
            )
        ).scalar_one()
        stage = (await session.get(Venture, venture.id)).stage
    assert Decimal(cap) == 0
    assert stage == "idea"
    assert len(runtime.fake_model.calls) == before


async def test_draft_confirmation_is_audited(client: AsyncClient, runtime: AppRuntime) -> None:
    await _import(client)
    ventures = await _by_slug(runtime)
    unit = await client.get(f"/console/ventures/{ventures['nyumba'].id}")
    assert unit.status_code == 200, unit.text
    body = unit.json()
    assert body["goal_draft"]["proposed"] is True
    proposed = next(row for row in body["kill_criteria"] if row["status"] == "proposed")
    confirmed = await client.post(
        f"/ventures/{ventures['nyumba'].id}/kill-criteria/{proposed['id']}/confirm"
    )
    assert confirmed.status_code == 200, confirmed.text
    goal = await client.post(f"/ventures/{ventures['nyumba'].id}/goal-draft/confirm")
    assert goal.status_code == 200, goal.text
    async with runtime.session_factory() as session:
        kinds = (
            (
                await session.execute(
                    text(
                        "SELECT kind FROM audit_events WHERE venture_id = :id AND kind IN "
                        "('confirm_kill_criterion', 'confirm_goal')"
                    ),
                    {"id": ventures["nyumba"].id},
                )
            )
            .scalars()
            .all()
        )
    assert set(kinds) == {"confirm_kill_criterion", "confirm_goal"}


async def test_model_cost_cap_denies_before_the_call(
    runtime: AppRuntime, client: AsyncClient
) -> None:
    await _import(client)
    venture = (await _by_slug(runtime))["nyumba"]
    async with runtime.session_factory() as session:
        async with session.begin():
            current = await session.get(Venture, venture.id)
            assert current is not None
            current.llm_cost_cap_usd = Decimal("0")
            with pytest.raises(DomainError) as caught:
                await runtime.gateway.invoke(
                    session,
                    identity=AgentIdentity(
                        agent_name="builder",
                        run_id=uuid4(),
                        venture_id=current.id,
                        operator_id=current.operator_id,
                    ),
                    venture=VentureContext(
                        venture_id=current.id,
                        stage=current.stage,
                        venture_type=current.venture_type,
                        bucket=current.bucket or "",
                    ),
                    tool_name="llm.complete",
                    args={
                        "agent": "builder",
                        "messages": [{"role": "user", "content": "hello"}],
                        "model": "fake-small",
                    },
                    estimate=usd_estimate(Decimal("0.01")),
                    approval=None,
                    idempotency_key=f"cost-cap:{uuid4()}",
                    work_item_id=None,
                )
    assert caught.value.code == "COST_CAP"
    assert runtime.fake_model.calls == []


def test_prod_refuses_the_fake_model_and_a_weak_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://aipos:aipos@127.0.0.1:5432/aipos")
    monkeypatch.setenv("AIPOS_ENV", "prod")
    monkeypatch.setenv("AIPOS_FAKE_LLM", "1")
    monkeypatch.setenv("AIPOS_API_KEY", "x" * 24)
    monkeypatch.setenv("AIPOS_ANTHROPIC_API_KEY", "sk-test")
    with pytest.raises(RuntimeError, match="AIPOS_FAKE_LLM"):
        load_settings()
    monkeypatch.setenv("AIPOS_FAKE_LLM", "0")
    monkeypatch.setenv("AIPOS_API_KEY", "change-me")
    with pytest.raises(RuntimeError, match="too weak"):
        load_settings()


async def test_github_connector_uses_the_response_and_stays_quiet_without_a_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/pulls"):
            return httpx.Response(200, json=[{}, {}])
        if path.endswith("/actions/runs"):
            return httpx.Response(200, json={"workflow_runs": [{"conclusion": "success"}]})
        return httpx.Response(
            200, json={"open_issues_count": 4, "pushed_at": "2026-12-01T00:00:00Z"}
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http:
        connector = GitHubConnector(http)
        quiet = await connector.collect(
            type("S", (), {"github_token": ""})(), {"repos": ["kc-vaultik/dar-property-ops"]}
        )
        assert quiet.status == "not_connected"
        assert quiet.facts == []
        live = await connector.collect(
            type("S", (), {"github_token": "token"})(),
            {"repos": ["kc-vaultik/dar-property-ops"]},
        )
    assert live.status == "ok"
    names = {fact.metric for fact in live.facts}
    assert {"open_issues", "open_pull_requests", "ci_passing"} <= names
    missing = await FileLedgerConnector().collect(
        object(), {"paths": ["/tmp/aipos-missing-ledger"]}
    )
    assert missing.status == "not_connected"
    assert missing.facts == []
    settings = type("S", (), {"polar_access_token": "", "cloudflare_api_token": ""})()
    polar = await PolarConnector().collect(settings, {"enabled": True})
    assert polar.status == "not_connected"
    assert polar.facts == []
    cloudflare = await CloudflareConnector().collect(settings, {"enabled": True})
    assert cloudflare.status == "not_connected"
    assert cloudflare.facts == []
    app = await GitHubAppConnector().collect(
        type("S", (), {"github_app_id": "", "github_app_private_key": ""})(),
        {"enabled": True},
    )
    assert app.status == "not_connected"
    assert app.facts == []


async def test_typedrail_repo_url_survives_reimport(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    await _import(client)
    venture_id = str((await _by_slug(runtime))["typedrail"].id)
    rejected = await client.post(
        f"/ventures/{venture_id}/repo", json={"url": "https://example.com/not-github"}
    )
    assert rejected.status_code == 422
    saved = await client.post(
        f"/ventures/{venture_id}/repo",
        json={"url": "https://github.com/kc-vaultik/typedrail"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["repo"] == "kc-vaultik/typedrail"
    await _import(client)
    unit = await client.get(f"/console/ventures/{venture_id}")
    assert unit.status_code == 200, unit.text
    assert unit.json()["repo_url"] == "https://github.com/kc-vaultik/typedrail"
    async with runtime.session_factory() as session:
        row = (
            await session.execute(select(Venture).where(Venture.slug == "typedrail"))
        ).scalar_one()
        assert row.connector_config["github"]["repos"] == ["kc-vaultik/typedrail"]
        audited = (
            await session.execute(
                text(
                    "SELECT count(*) FROM audit_events WHERE venture_id = :id AND kind = 'set_repo_url'"
                ),
                {"id": venture_id},
            )
        ).scalar_one()
    assert audited == 1
