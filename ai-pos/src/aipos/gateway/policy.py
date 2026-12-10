"""Code-enforced policy gateway. Prompt text is not a control.

Check order: identity, allow-list, reserve, environment policy, staged approval.
Live-trade tools are not registered, so they fail before any of those checks can allow them.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.agents.fake_llm import Completion, FakeChatModel
from aipos.agents.registry import AGENTS, AgentSpec
from aipos.budgets.service import (
    audit,
    commit_reservation,
    consume_from_reservation,
    release_reservation,
    reserve,
)
from aipos.errors import DomainError
from aipos.gateway.effects import apply_tool
from aipos.gateway.tools import ToolRegistry
from aipos.ledger.orm import Claim, CostEvent, ModelPrice, ToolInvocation, Venture, utcnow
from contracts.budget import Estimate
from contracts.enums import GATED_ACTION_CLASSES, LIVE_TRADE_TOOLS, ReservationKind

READ_TOOLS = frozenset({"ledger.read", "claims.read"})
LOCAL_TOOLS = frozenset({"artifact.write", "llm.complete", "metered_work"})
OPERATOR_TOOLS = frozenset({"record_directive", "set_priority", "set_goal", "set_unit_status"})
GATED_TOOLS = frozenset(
    {
        "send_external_message",
        "spend_cash",
        "scale_venture",
        "kill_venture",
        "raise_budget",
        "publish",
        "use_secret",
        "move_cash",
    }
)


@dataclass(frozen=True, slots=True)
class AgentIdentity:
    agent_name: str
    run_id: UUID
    venture_id: UUID
    operator_id: UUID


@dataclass(frozen=True, slots=True)
class VentureContext:
    venture_id: UUID
    stage: str
    venture_type: str
    bucket: str


def environment_allows(env: str, stage: str, venture_type: str, tool_name: str) -> bool:
    """Positive allow-list by environment, stage, and venture type."""
    if tool_name in LIVE_TRADE_TOOLS:
        return False
    if tool_name == "paper_fill":
        return (
            venture_type == "trading_experiment"
            and env in {"dev", "paper"}
            and stage not in {"archived", "kill"}
        )
    if stage == "archived":
        return tool_name in READ_TOOLS
    if stage == "kill" and tool_name not in READ_TOOLS | {"artifact.write"} | OPERATOR_TOOLS:
        return False
    allowed = READ_TOOLS | LOCAL_TOOLS | GATED_TOOLS | OPERATOR_TOOLS
    return tool_name in allowed and env in {"dev", "paper", "prod"}


class PolicyGateway:
    def __init__(
        self,
        registry: ToolRegistry,
        *,
        env: str,
        fake_model: FakeChatModel | None,
        settings: object | None = None,
    ) -> None:
        self.registry = registry
        self.env = env
        self.fake_model = fake_model
        self.settings = settings

    async def invoke(
        self,
        session: AsyncSession,
        *,
        identity: AgentIdentity,
        venture: VentureContext,
        tool_name: str,
        args: dict[str, Any],
        estimate: Estimate,
        approval: str | None,
        idempotency_key: str,
        work_item_id: UUID | None,
        draw_key: str | None = None,
    ) -> dict[str, Any]:
        spec = self._identity_and_allowlist(identity, tool_name)
        replay = await self._replay(session, idempotency_key)
        if replay is not None:
            return {"status": "ok", "output": replay, "replay": True}

        if tool_name == "llm.complete":
            await self._enforce_cost_cap(session, identity)
        # 3. Reserve (or draw an existing work-item hold), then 4. environment policy.
        if draw_key is None:
            await reserve(
                session,
                venture_id=venture.venture_id,
                kind=estimate.kind.value,
                amount=estimate.amount,
                idempotency_key=idempotency_key,
                work_item_id=work_item_id,
                actor=identity.agent_name,
            )
        else:
            await consume_from_reservation(
                session,
                idempotency_key=draw_key,
                actual=estimate.amount,
                actor=identity.agent_name,
            )
        if not environment_allows(self.env, venture.stage, venture.venture_type, tool_name):
            if draw_key is None:
                await release_reservation(
                    session, idempotency_key=idempotency_key, actor=identity.agent_name
                )
            await self._deny(session, identity, venture, tool_name, "environment", work_item_id)
            raise DomainError(
                "ENVIRONMENT_DENIED",
                "tool is not on the environment allow-list",
                status=403,
                details={"tool": tool_name, "env": self.env, "stage": venture.stage},
            )

        if spec.action_class in GATED_ACTION_CLASSES or tool_name in GATED_TOOLS:
            if approval is None:
                await audit(
                    session,
                    "interrupt",
                    actor=identity.agent_name,
                    venture_id=venture.venture_id,
                    work_item_id=work_item_id,
                    payload={"tool": tool_name, "idempotency_key": idempotency_key},
                )
                return {"status": "needs_approval", "output": None, "replay": False}
            if approval == "reject":
                if draw_key is None:
                    await release_reservation(
                        session, idempotency_key=idempotency_key, actor=identity.agent_name
                    )
                await audit(
                    session,
                    "deny",
                    actor=identity.agent_name,
                    venture_id=venture.venture_id,
                    work_item_id=work_item_id,
                    payload={"tool": tool_name, "reason": "rejected"},
                )
                return {"status": "denied", "output": None, "replay": False}
            if approval not in {"approve", "edit"}:
                if draw_key is None:
                    await release_reservation(
                        session, idempotency_key=idempotency_key, actor=identity.agent_name
                    )
                raise DomainError("APPROVAL_REQUIRED", "staged approval missing", status=409)

        output = await self._execute(session, tool_name, args, identity)
        self.registry.calls.append(
            {"tool": tool_name, "args": args, "idempotency_key": idempotency_key}
        )
        session.add(
            ToolInvocation(
                idempotency_key=idempotency_key,
                venture_id=venture.venture_id,
                work_item_id=work_item_id,
                tool_name=tool_name,
                args=_jsonish(args),
                result=_jsonish(output),
                status="succeeded",
                created_at=utcnow(),
            )
        )
        if draw_key is None:
            await commit_reservation(
                session, idempotency_key=idempotency_key, actor=identity.agent_name
            )
        if tool_name == "llm.complete":
            await self._record_cost(session, identity, venture, work_item_id, output)
        await audit(
            session,
            "allow",
            actor=identity.agent_name,
            venture_id=venture.venture_id,
            work_item_id=work_item_id,
            payload={"tool": tool_name, "idempotency_key": idempotency_key},
        )
        return {"status": "ok", "output": output, "replay": False}

    def _identity_and_allowlist(self, identity: AgentIdentity, tool_name: str) -> Any:
        if tool_name in LIVE_TRADE_TOOLS:
            raise DomainError(
                "LIVE_TRADE_DENIED",
                "live trade tools are not callable in v1",
                status=403,
                details={"tool": tool_name},
            )
        agent: AgentSpec | None = AGENTS.get(identity.agent_name)
        if agent is None:
            raise DomainError(
                "UNKNOWN_AGENT",
                "agent is not registered",
                status=403,
                details={"agent": identity.agent_name},
            )
        if identity.venture_id is None or identity.operator_id is None or identity.run_id is None:
            raise DomainError(
                "IDENTITY_INCOMPLETE", "agent, run, venture, and operator are required", status=403
            )
        try:
            spec = self.registry.get(tool_name)
        except KeyError as exc:
            raise DomainError(
                "UNKNOWN_TOOL", "tool is not registered", status=403, details={"tool": tool_name}
            ) from exc
        if tool_name not in agent.tools:
            raise DomainError(
                "NOT_ALLOW_LISTED",
                "tool is not on this agent's allow-list",
                status=403,
                details={"agent": identity.agent_name, "tool": tool_name},
            )
        return spec

    async def _deny(
        self,
        session: AsyncSession,
        identity: AgentIdentity,
        venture: VentureContext,
        tool_name: str,
        reason: str,
        work_item_id: UUID | None,
    ) -> None:
        await audit(
            session,
            "deny",
            actor=identity.agent_name,
            venture_id=venture.venture_id,
            work_item_id=work_item_id,
            payload={"tool": tool_name, "reason": reason},
        )

    async def _replay(self, session: AsyncSession, idempotency_key: str) -> dict[str, Any] | None:
        row = (
            await session.execute(
                select(ToolInvocation).where(ToolInvocation.idempotency_key == idempotency_key)
            )
        ).scalar_one_or_none()
        if row is None or row.status != "succeeded":
            return None
        result = row.result
        if isinstance(result, dict):
            return result
        return {"result": result}

    async def _complete(self, args: dict[str, Any]) -> Completion:
        agent = str(args["agent"])
        messages = list(args["messages"])
        if self.fake_model is not None:
            return self.fake_model.complete(agent=agent, messages=messages)
        from aipos.agents.live_llm import GEMINI_MODEL, LiveChatModel

        provider = str(getattr(self.settings, "llm_provider", "gemini") or "gemini")
        base_url = str(getattr(self.settings, "llm_base_url", "") or "")
        configured_model = str(getattr(self.settings, "llm_model", "") or "")
        if provider == "gemini":
            key = str(getattr(self.settings, "gemini_api_key", "") or "")
            model = configured_model or GEMINI_MODEL
        elif provider == "groq":
            key = str(getattr(self.settings, "groq_api_key", "") or "")
            model = configured_model or str(args.get("model") or "")
        elif provider in {"openai", "openai_compatible"}:
            key = str(
                getattr(self.settings, "llm_api_key", "")
                or getattr(self.settings, "openai_api_key", "")
                or ""
            )
            model = configured_model or str(args.get("model") or "gpt-4o-mini")
        else:
            provider = "anthropic"
            key = str(getattr(self.settings, "anthropic_api_key", "") or "")
            model = configured_model or str(args.get("model") or "claude-haiku-4-5")
        if not key or not model:
            raise DomainError("LLM_NOT_CONFIGURED", "no live model key is configured", status=503)
        completion = await LiveChatModel(provider, key, model, base_url=base_url).acomplete(
            agent=agent, messages=messages
        )
        if agent == "builder" and isinstance(completion.content, dict):
            return Completion(
                content={"artifact": str(completion.content.get("text") or ""), "assumptions": []},
                usage=completion.usage,
                model=completion.model,
            )
        return completion

    async def _enforce_cost_cap(self, session: AsyncSession, identity: AgentIdentity) -> None:
        venture = await session.get(Venture, identity.venture_id)
        venture_cap = None if venture is None else venture.llm_cost_cap_usd
        global_cap = getattr(self.settings, "global_cost_cap_usd", None)
        if venture_cap is None and global_cap is None:
            return
        if venture_cap is not None:
            spent = await session.scalar(
                select(func.coalesce(func.sum(CostEvent.usd), 0)).where(
                    CostEvent.venture_id == identity.venture_id
                )
            )
            if Decimal(spent or 0) >= Decimal(venture_cap):
                await audit(
                    session,
                    "deny",
                    actor=identity.agent_name,
                    venture_id=identity.venture_id,
                    payload={"tool": "llm.complete", "reason": "venture_cost_cap"},
                )
                raise DomainError("COST_CAP", "venture model cost cap is exhausted", status=409)
        if global_cap is not None:
            spent = await session.scalar(select(func.coalesce(func.sum(CostEvent.usd), 0)))
            if Decimal(spent or 0) >= Decimal(global_cap):
                await audit(
                    session,
                    "deny",
                    actor=identity.agent_name,
                    venture_id=identity.venture_id,
                    payload={"tool": "llm.complete", "reason": "global_cost_cap"},
                )
                raise DomainError("COST_CAP", "global model cost cap is exhausted", status=409)

    async def _execute(
        self,
        session: AsyncSession,
        tool_name: str,
        args: dict[str, Any],
        identity: AgentIdentity,
    ) -> dict[str, Any]:
        if tool_name == "llm.complete":
            from aipos.observability.tracing import get_tracer

            with get_tracer().start_as_current_span("chat") as span:
                span.set_attribute("gen_ai.operation.name", "chat")
                provider = (
                    "fake"
                    if self.fake_model is not None
                    else str(getattr(self.settings, "llm_provider", "anthropic"))
                )
                model_name = str(args.get("model") or "fake-small")
                span.set_attribute("gen_ai.provider.name", provider)
                span.set_attribute("gen_ai.request.model", model_name)
                span.set_attribute("gen_ai.agent.name", str(args.get("agent")))
                span.set_attribute("venture.id", str(identity.venture_id))
                completion = await self._complete(args)
                span.set_attribute("gen_ai.response.model", completion.model)
                span.set_attribute("gen_ai.usage.input_tokens", completion.usage.input_tokens)
                span.set_attribute("gen_ai.usage.output_tokens", completion.usage.output_tokens)
            return {
                "content": completion.content,
                "model": completion.model,
                "usage": {
                    "input_tokens": completion.usage.input_tokens,
                    "output_tokens": completion.usage.output_tokens,
                },
            }
        if tool_name == "ledger.read":
            rows = (
                await session.execute(
                    select(Claim.id).where(Claim.venture_id == UUID(str(args["venture_id"])))
                )
            ).scalars()
            return {"claim_ids": [str(item) for item in rows]}
        if tool_name == "claims.read":
            return await self._execute(session, "ledger.read", args, identity)
        applied = await apply_tool(
            session, venture_id=identity.venture_id, tool_name=tool_name, args=args
        )
        if applied is not None:
            return applied
        spec = self.registry.get(tool_name)
        return await spec.fn(dict(args))

    async def _record_cost(
        self,
        session: AsyncSession,
        identity: AgentIdentity,
        venture: VentureContext,
        work_item_id: UUID | None,
        output: dict[str, Any],
    ) -> None:
        usage = output["usage"]
        model_name = str(output["model"])
        price = (
            (
                await session.execute(
                    select(ModelPrice)
                    .where(ModelPrice.model_name == model_name)
                    .order_by(ModelPrice.version.desc())
                )
            )
            .scalars()
            .first()
        )
        if price is None:
            raise DomainError("PRICE_MISSING", f"no model price for {model_name}", status=500)
        input_tokens = int(usage["input_tokens"])
        output_tokens = int(usage["output_tokens"])
        usd = (Decimal(input_tokens) * price.input_usd_per_token) + (
            Decimal(output_tokens) * price.output_usd_per_token
        )
        session.add(
            CostEvent(
                venture_id=venture.venture_id,
                work_item_id=work_item_id,
                agent_run_id=None,
                model=model_name,
                price_version=price.version,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                usd=usd,
                created_at=utcnow(),
            )
        )


def _jsonish(value: Any) -> dict[str, Any]:
    import json

    return json.loads(json.dumps(value, default=str))


def usd_estimate(amount: Decimal) -> Estimate:
    return Estimate(kind=ReservationKind.usd, amount=amount)
