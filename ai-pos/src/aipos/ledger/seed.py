"""Idempotent reference data. Safe to run on every boot and after a test truncate."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.agents.registry import AGENTS
from aipos.budgets.feasible import BUCKET_CAP_USD
from aipos.config import Settings
from aipos.ledger.orm import AgentDefinition, ModelPrice, Operator, PolicyDocument, StrategicBucket

OPERATOR_ID = UUID("00000000-0000-4000-8000-000000000001")

PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "fake-small": (Decimal("0.000001"), Decimal("0.000002")),
    "fake-medium": (Decimal("0.000010"), Decimal("0.000020")),
    "fake-large": (Decimal("0.000100"), Decimal("0.000200")),
}


async def seed(session: AsyncSession, settings: Settings) -> Operator:
    operator = await session.get(Operator, OPERATOR_ID)
    if operator is None:
        operator = Operator(id=OPERATOR_ID, name=settings.operator_name)
        session.add(operator)
    for name, cap in BUCKET_CAP_USD.items():
        if await session.get(StrategicBucket, name) is None:
            session.add(StrategicBucket(name=name, weekly_usd_cap=cap))
    for model, (inp, out) in PRICES.items():
        existing = (
            await session.execute(
                select(ModelPrice).where(ModelPrice.model_name == model, ModelPrice.version == 1)
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                ModelPrice(
                    model_name=model,
                    version=1,
                    input_usd_per_token=inp,
                    output_usd_per_token=out,
                )
            )
    for spec in AGENTS.values():
        existing_agent = (
            await session.execute(select(AgentDefinition).where(AgentDefinition.name == spec.name))
        ).scalar_one_or_none()
        if existing_agent is None:
            session.add(
                AgentDefinition(
                    name=spec.name,
                    version=spec.version,
                    role=spec.role,
                    model_allowlist=list(spec.models),
                    tool_allowlist=sorted(spec.tools),
                    prompt_sha256=spec.prompt_sha256,
                    status="active",
                )
            )
    policy = (
        await session.execute(
            select(PolicyDocument).where(PolicyDocument.name == "v1", PolicyDocument.version == 1)
        )
    ).scalar_one_or_none()
    if policy is None:
        session.add(
            PolicyDocument(
                name="v1",
                version=1,
                body={
                    "live_trade": "denied",
                    "gated": [
                        "spend_cash",
                        "send_external_message",
                        "scale_venture",
                        "kill_venture",
                        "raise_budget",
                    ],
                    "budget_http_status": 409,
                },
            )
        )
    await session.flush()
    return operator
