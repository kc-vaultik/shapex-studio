"""One outer StateGraph. Routing is code. Agents are workers inside nodes."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.agents.builder import BUILDER_SYSTEM
from aipos.agents.registry import AGENTS, select_model
from aipos.agents.verifier import VERIFIER_SYSTEM
from aipos.budgets.feasible import load_feasible_set, persist_snapshot
from aipos.budgets.service import audit, release_if_open, release_reservation, reserve
from aipos.context import get_runtime
from aipos.errors import DomainError
from aipos.gateway.policy import AgentIdentity, VentureContext, usd_estimate
from aipos.handoffs.diff import diff_payloads, payload_hash
from aipos.handoffs.validate import validate_outgoing
from aipos.ledger.orm import (
    AgentRun,
    ApprovalDecision,
    ApprovalRequest,
    Artifact,
    Claim,
    CompletionReceipt,
    CostEvent,
    HandoffEvent,
    HiddenRubric,
    ModelPrice,
    Venture,
    WorkItem,
    utcnow,
)
from aipos.observability.redact import redact_obj
from aipos.observability.tracing import get_tracer
from contracts.enums import GATED_ACTION_CLASSES
from contracts.receipt import CostActuals

Route = Literal[
    "research", "validate", "end", "builder", "rollback", "rebuild", "approval", "fail", "complete"
]


class WorkflowState(TypedDict, total=False):
    """JSON-friendly workflow state. The graph, not an LLM, owns every transition."""

    venture_id: str
    work_item_id: str
    run_id: str
    trace_id: str
    operator_id: str
    objective: str
    needs_research: bool
    proposed_action: str
    action_args: dict[str, Any]
    public_acceptance_criteria: list[str]
    idempotency_key: str
    force_invalid_handoff: bool
    max_rev: int
    verifier_should_fail_times: int
    estimated_usd: str
    estimated_tokens: int
    estimated_hours: str
    deadline: str
    approval_timeout_s: int
    last_valid_node: str
    handoff_rejected: bool
    handoff_error: str
    handoff: dict[str, Any]
    builder_output: dict[str, Any]
    builder_messages: list[dict[str, Any]]
    verifier_reports: list[dict[str, Any]]
    verifier_pass: bool
    approval_decision: str
    tool_result: dict[str, Any] | None
    status: str
    receipt_id: str
    ack_pending: bool
    rolled_back: bool
    restored_checkpoint_id: str
    feasible_set: dict[str, Any]
    research_claim_ids: list[str]
    venture_stage: str
    venture_type: str
    venture_bucket: str


def build_graph() -> StateGraph[Any]:
    graph: StateGraph[Any] = StateGraph(WorkflowState)
    graph.add_node("reserve_feasible_set", reserve_feasible_set)
    graph.add_node("research_read_only", research_read_only)
    graph.add_node("validate_handoff", validate_handoff)
    graph.add_node("builder", builder_node)
    graph.add_node("verifier", verifier_node)
    graph.add_node("approval_if_needed", approval_if_needed)
    graph.add_node("write_completion", write_completion)
    graph.add_node("await_ack", await_ack)
    graph.add_node("rollback", rollback_node)
    graph.add_node("fail", fail_node)
    graph.add_edge(START, "reserve_feasible_set")
    graph.add_conditional_edges(
        "reserve_feasible_set",
        route_after_reserve,
        {"research": "research_read_only", "validate": "validate_handoff", "end": END},
    )
    graph.add_edge("research_read_only", "validate_handoff")
    graph.add_conditional_edges(
        "validate_handoff",
        route_after_validate,
        {"builder": "builder", "rollback": "rollback", "approval": "approval_if_needed"},
    )
    graph.add_edge("rollback", END)
    graph.add_edge("builder", "verifier")
    graph.add_conditional_edges(
        "verifier",
        route_after_verifier,
        {"rebuild": "builder", "approval": "approval_if_needed", "fail": "fail"},
    )
    graph.add_conditional_edges(
        "approval_if_needed",
        route_after_approval,
        {"complete": "write_completion", "end": END},
    )
    graph.add_edge("write_completion", "await_ack")
    graph.add_edge("await_ack", END)
    graph.add_edge("fail", END)
    return graph


def route_after_reserve(state: WorkflowState) -> str:
    if state.get("status") == "failed":
        return "end"
    if state.get("needs_research"):
        return "research"
    return "validate"


def route_after_validate(state: WorkflowState) -> str:
    if state.get("handoff_rejected"):
        return "rollback"
    # A gated action is already specified by the operator. Skip the model so a
    # zero cash cap can still open the approval interrupt.
    if state.get("proposed_action") in GATED_ACTION_CLASSES:
        return "approval"
    return "builder"


def route_after_verifier(state: WorkflowState) -> str:
    if state.get("verifier_pass"):
        return "approval"
    attempts = len(state.get("verifier_reports") or [])
    max_rev = int(state.get("max_rev", 2))
    # max_rev is the number of rebuilds allowed after the first attempt.
    if attempts <= max_rev:
        return "rebuild"
    return "fail"


def route_after_approval(state: WorkflowState) -> str:
    if state.get("approval_decision") in {"reject", "hold"} or state.get("status") in {
        "failed",
        "hold",
    }:
        return "end"
    return "complete"


async def reserve_feasible_set(state: WorkflowState) -> dict[str, Any]:
    rt = get_runtime()
    async with rt.session_factory() as session:
        async with session.begin():
            work, venture = await _load(session, state["work_item_id"])
            feasible = await load_feasible_set(session, venture.id, venture.stage, venture.bucket)
            await persist_snapshot(session, feasible, work_item_id=work.id)
            work.status = "running"
            work.updated_at = utcnow()
    return {
        "feasible_set": json.loads(feasible.model_dump_json()),
        "last_valid_node": "reserve_feasible_set",
        "status": "running",
        "venture_stage": venture.stage,
        "venture_type": venture.venture_type,
        "venture_bucket": venture.bucket,
    }


async def research_read_only(state: WorkflowState) -> dict[str, Any]:
    """Read-only. Returns claim ids already on the ledger. It does not invent numbers."""
    rt = get_runtime()
    async with rt.session_factory() as session:
        async with session.begin():
            work, venture = await _load(session, state["work_item_id"])
            result = await rt.gateway.invoke(
                session,
                identity=_identity(state, "research"),
                venture=_venture(venture),
                tool_name="ledger.read",
                args={"venture_id": str(venture.id)},
                estimate=usd_estimate(Decimal("0")),
                approval=None,
                idempotency_key=f"research:{work.id}",
                work_item_id=work.id,
            )
    return {
        "research_claim_ids": result["output"].get("claim_ids", []),
        "last_valid_node": "research_read_only",
    }


async def validate_handoff(state: WorkflowState) -> dict[str, Any]:
    rt = get_runtime()
    now = datetime.now(UTC)
    envelope, sent, error = validate_outgoing(state, now=now)
    sent_safe = redact_obj(sent)
    from_agent = "control_plane"
    to_agent = "builder"
    span_name = f"handoff.{from_agent}.{to_agent}"
    if error is not None:
        received = None
        status = "rejected"
        diff = diff_payloads(sent_safe, None)
        async with rt.session_factory() as session:
            async with session.begin():
                await _record_handoff(
                    session,
                    state,
                    from_agent=from_agent,
                    to_agent=to_agent,
                    status=status,
                    sent=sent_safe,
                    received=received,
                    diff=diff,
                )
                work = await session.get(WorkItem, UUID(state["work_item_id"]))
                if work is not None:
                    work.status = "rolled_back"
                    work.updated_at = utcnow()
                await release_if_open(
                    session,
                    idempotency_key=f"work:{state['work_item_id']}:estimate:usd",
                    actor="control_plane",
                )
        with get_tracer().start_as_current_span(span_name) as span:
            _annotate_handoff(span, state, from_agent, to_agent, sent_safe, None, status)
        return {
            "handoff_rejected": True,
            "handoff_error": str(error.errors()[:4]),
            "status": "rolled_back",
        }
    assert envelope is not None
    received = redact_obj(json.loads(envelope.model_dump_json()))
    diff = diff_payloads(sent_safe, received)
    async with rt.session_factory() as session:
        async with session.begin():
            await _record_handoff(
                session,
                state,
                from_agent=from_agent,
                to_agent=to_agent,
                status="accepted",
                sent=sent_safe,
                received=received,
                diff=diff,
            )
    with get_tracer().start_as_current_span(span_name) as span:
        _annotate_handoff(span, state, from_agent, to_agent, sent_safe, received, "accepted")
    return {
        "handoff": received,
        "handoff_rejected": False,
        "last_valid_node": "validate_handoff",
    }


async def builder_node(state: WorkflowState) -> dict[str, Any]:
    rt = get_runtime()
    messages = [
        {"role": "system", "content": BUILDER_SYSTEM},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "objective": state.get("objective"),
                    "acceptance_criteria": state.get("public_acceptance_criteria"),
                    "handoff": state.get("handoff"),
                },
                default=str,
            ),
        },
    ]
    model = select_model(AGENTS["builder"].models)
    async with rt.session_factory() as session:
        async with session.begin():
            work, venture = await _load(session, state["work_item_id"])
            usd = await _model_usd(session, "builder", model)
            result = await rt.gateway.invoke(
                session,
                identity=_identity(state, "builder"),
                venture=_venture(venture),
                tool_name="llm.complete",
                args={"agent": "builder", "messages": messages, "model": model},
                estimate=usd_estimate(usd),
                approval=None,
                idempotency_key=f"llm:{work.id}:builder:{len(state.get('verifier_reports') or [])}",
                work_item_id=work.id,
                draw_key=f"work:{work.id}:estimate:usd",
            )
            output = result["output"]["content"]
            session.add(
                AgentRun(
                    work_item_id=work.id,
                    venture_id=venture.id,
                    agent_name="builder",
                    agent_version=AGENTS["builder"].version,
                    prompt_sha256=AGENTS["builder"].prompt_sha256,
                    input_messages=messages,
                    output=output,
                    trace_id=str(state["trace_id"]),
                )
            )
            session.add(
                Artifact(
                    venture_id=venture.id,
                    work_item_id=work.id,
                    kind="builder_report",
                    body=output,
                )
            )
    return {"builder_output": output, "builder_messages": messages, "last_valid_node": "builder"}


async def verifier_node(state: WorkflowState) -> dict[str, Any]:
    rt = get_runtime()
    async with rt.session_factory() as session:
        async with session.begin():
            work, venture = await _load(session, state["work_item_id"])
            rubric = (
                await session.execute(
                    select(HiddenRubric.body).where(HiddenRubric.work_item_id == work.id)
                )
            ).scalar_one()
            # The rubric is local to this node. It is not written back into graph state.
            messages = [
                {"role": "system", "content": VERIFIER_SYSTEM + rubric},
                {"role": "user", "content": json.dumps(state.get("builder_output"), default=str)},
            ]
            model = select_model(AGENTS["verifier"].models)
            usd = await _model_usd(session, "verifier", model)
            attempts = len(state.get("verifier_reports") or [])
            await rt.gateway.invoke(
                session,
                identity=_identity(state, "verifier"),
                venture=_venture(venture),
                tool_name="llm.complete",
                args={"agent": "verifier", "messages": messages, "model": model},
                estimate=usd_estimate(usd),
                approval=None,
                idempotency_key=f"llm:{work.id}:verifier:{attempts}",
                work_item_id=work.id,
                draw_key=f"work:{work.id}:estimate:usd",
            )
            fails_left = int(state.get("verifier_should_fail_times") or 0)
            output = state.get("builder_output") or {}
            structural = (
                isinstance(output, dict)
                and isinstance(output.get("artifact"), str)
                and isinstance(output.get("assumptions"), list)
            )
            passed = bool(structural and fails_left <= 0)
            reports = list(state.get("verifier_reports") or [])
            reports.append({"pass": passed, "attempt": attempts + 1, "brief": "refute this"})
            session.add(
                AgentRun(
                    work_item_id=work.id,
                    venture_id=venture.id,
                    agent_name="verifier",
                    agent_version=AGENTS["verifier"].version,
                    prompt_sha256=AGENTS["verifier"].prompt_sha256,
                    input_messages=messages,
                    output={"pass": passed, "brief": "refute this"},
                    trace_id=str(state["trace_id"]),
                )
            )
    return {
        "verifier_pass": passed,
        "verifier_reports": reports,
        "verifier_should_fail_times": max(fails_left - 1, 0) if not passed else fails_left,
        "last_valid_node": "verifier",
    }


async def approval_if_needed(state: WorkflowState) -> dict[str, Any]:
    action = str(state.get("proposed_action") or "none")
    if action == "none":
        return {"approval_decision": "not_required", "last_valid_node": "approval_if_needed"}
    rt = get_runtime()
    idem = f"tool:{state['work_item_id']}:{action}"
    kind_amount = _action_amount(action, state.get("action_args") or {})
    async with rt.session_factory() as session:
        async with session.begin():
            request = await _ensure_request(session, state, idem)
            if kind_amount > 0:
                await reserve(
                    session,
                    venture_id=UUID(state["venture_id"]),
                    kind="usd",
                    amount=kind_amount,
                    idempotency_key=idem,
                    work_item_id=UUID(state["work_item_id"]),
                    actor="control_plane",
                )
            request_id = str(request.id)
            timeout_at = request.timeout_at.isoformat()
    decision = interrupt(
        {
            "request_id": request_id,
            "work_item_id": state["work_item_id"],
            "venture_id": state["venture_id"],
            "action_class": action,
            "args": state.get("action_args") or {},
            "idempotency_key": idem,
            "timeout_at": timeout_at,
        }
    )
    if not isinstance(decision, dict):
        raise DomainError("APPROVAL_PAYLOAD", "resume payload must be an object", status=422)
    choice = str(decision.get("decision") or "")
    args = dict(state.get("action_args") or {})
    if choice == "edit":
        args = dict(decision.get("args") or args)
    async with rt.session_factory() as session:
        async with session.begin():
            request = await _ensure_request(session, state, idem)
            if datetime.now(UTC) > request.timeout_at and choice != "hold":
                await _decide(session, request.id, "hold", None, "timeout")
                if kind_amount > 0:
                    await release_reservation(session, idempotency_key=idem, actor="control_plane")
                await release_if_open(
                    session,
                    idempotency_key=f"work:{state['work_item_id']}:estimate:usd",
                    actor="control_plane",
                )
                await _set_status(session, state["work_item_id"], "failed")
                await audit(
                    session,
                    "resume",
                    actor="operator",
                    venture_id=UUID(state["venture_id"]),
                    work_item_id=UUID(state["work_item_id"]),
                    payload={"decision": "hold", "reason": "timeout"},
                )
                return {"approval_decision": "hold", "status": "failed"}
            if choice == "reject":
                if kind_amount > 0:
                    await release_reservation(session, idempotency_key=idem, actor="control_plane")
                await release_if_open(
                    session,
                    idempotency_key=f"work:{state['work_item_id']}:estimate:usd",
                    actor="control_plane",
                )
                await _decide(session, request.id, "reject", None, decision.get("reason"))
                await _set_status(session, state["work_item_id"], "failed")
                await audit(
                    session,
                    "resume",
                    actor="operator",
                    venture_id=UUID(state["venture_id"]),
                    work_item_id=UUID(state["work_item_id"]),
                    payload={"decision": "reject"},
                )
                return {
                    "approval_decision": "reject",
                    "status": "failed",
                    "last_valid_node": "approval_if_needed",
                }
            if choice not in {"approve", "edit"}:
                raise DomainError(
                    "APPROVAL_DECISION", "decision must be approve, edit, or reject", status=422
                )
            work, venture = await _load(session, state["work_item_id"])
            amount = _action_amount(action, args)
            result = await rt.gateway.invoke(
                session,
                identity=_identity(state, "control_plane"),
                venture=_venture(venture),
                tool_name=action,
                args=args,
                estimate=usd_estimate(amount),
                approval=choice,
                idempotency_key=idem,
                work_item_id=work.id,
            )
            await _decide(
                session,
                request.id,
                "edited" if choice == "edit" else "approve",
                args,
                decision.get("reason"),
            )
            await audit(
                session,
                "resume",
                actor="operator",
                venture_id=venture.id,
                work_item_id=work.id,
                payload={"decision": choice, "tool_status": result["status"]},
            )
    return {
        "approval_decision": choice,
        "tool_result": result["output"],
        "action_args": args,
        "status": "running",
        "last_valid_node": "approval_if_needed",
    }


async def write_completion(state: WorkflowState) -> dict[str, Any]:
    rt = get_runtime()
    async with rt.session_factory() as session:
        async with session.begin():
            work, venture = await _load(session, state["work_item_id"])
            existing = (
                await session.execute(
                    select(CompletionReceipt).where(CompletionReceipt.work_item_id == work.id)
                )
            ).scalar_one_or_none()
            if existing is None:
                costs = list(
                    (
                        await session.execute(
                            select(CostEvent).where(CostEvent.work_item_id == work.id)
                        )
                    ).scalars()
                )
                artifacts = list(
                    (
                        await session.execute(
                            select(Artifact.id).where(Artifact.work_item_id == work.id)
                        )
                    ).scalars()
                )
                claims = list(
                    (
                        await session.execute(
                            select(Claim.id).where(Claim.venture_id == venture.id)
                        )
                    ).scalars()
                )
                actuals = CostActuals(
                    input_tokens=sum(row.input_tokens for row in costs),
                    output_tokens=sum(row.output_tokens for row in costs),
                    usd=sum((row.usd for row in costs), start=Decimal("0")),
                    operator_hours=Decimal("0"),
                    cash_cents=0,
                )
                existing = CompletionReceipt(
                    work_item_id=work.id,
                    idempotency_key=f"receipt:{work.idempotency_key}",
                    artifact_ids=[str(item) for item in artifacts],
                    claim_ids=[str(item) for item in claims],
                    cost_actuals=json.loads(actuals.model_dump_json()),
                    verifier_pass=bool(state.get("verifier_pass")),
                    schema_version=1,
                    acknowledged_at=None,
                )
                session.add(existing)
                await session.flush()
            # Status stays completing until the separate ack write. Never done here.
            work.status = "completing"
            work.updated_at = utcnow()
            receipt_id = str(existing.id)
    return {"receipt_id": receipt_id, "status": "completing", "last_valid_node": "write_completion"}


async def await_ack(state: WorkflowState) -> dict[str, Any]:
    """Records that acknowledgement is still required. It does not set acknowledged_at."""
    return {"ack_pending": True, "status": "completing", "last_valid_node": "await_ack"}


async def rollback_node(state: WorkflowState) -> dict[str, Any]:
    return {"rolled_back": True, "status": "rolled_back"}


async def fail_node(state: WorkflowState) -> dict[str, Any]:
    rt = get_runtime()
    async with rt.session_factory() as session:
        async with session.begin():
            await _set_status(session, state["work_item_id"], "failed")
            await release_if_open(
                session,
                idempotency_key=f"work:{state['work_item_id']}:estimate:usd",
                actor="control_plane",
            )
    return {"status": "failed"}


def _identity(state: WorkflowState, agent: str) -> AgentIdentity:
    return AgentIdentity(
        agent_name=agent,
        run_id=UUID(str(state["run_id"])),
        venture_id=UUID(str(state["venture_id"])),
        operator_id=UUID(str(state["operator_id"])),
    )


def _venture(venture: Venture) -> VentureContext:
    return VentureContext(
        venture_id=venture.id,
        stage=venture.stage,
        venture_type=venture.venture_type,
        bucket=venture.bucket,
    )


async def _load(session: AsyncSession, work_item_id: str) -> tuple[WorkItem, Venture]:
    work = await session.get(WorkItem, UUID(str(work_item_id)))
    if work is None:
        raise DomainError("WORK_ITEM_MISSING", "work item not found", status=404)
    venture = await session.get(Venture, work.venture_id)
    if venture is None:
        raise DomainError("VENTURE_MISSING", "venture not found", status=404)
    return work, venture


async def _set_status(session: AsyncSession, work_item_id: str, status: str) -> None:
    work = await session.get(WorkItem, UUID(str(work_item_id)))
    if work is None:
        raise DomainError("WORK_ITEM_MISSING", "work item not found", status=404)
    work.status = status
    work.updated_at = utcnow()


async def _model_usd(session: AsyncSession, agent: str, model: str) -> Decimal:
    rt = get_runtime()
    usage = rt.fake_model.peek_usage(agent)
    price = (
        (
            await session.execute(
                select(ModelPrice)
                .where(ModelPrice.model_name == model)
                .order_by(ModelPrice.version.desc())
            )
        )
        .scalars()
        .first()
    )
    if price is None:
        raise DomainError("PRICE_MISSING", f"no price for {model}", status=500)
    return (Decimal(usage.input_tokens) * price.input_usd_per_token) + (
        Decimal(usage.output_tokens) * price.output_usd_per_token
    )


def _action_amount(action: str, args: dict[str, Any]) -> Decimal:
    if action == "spend_cash":
        if "usd" not in args:
            raise DomainError("VALIDATION_ERROR", "spend_cash requires args.usd", status=422)
        return Decimal(str(args["usd"]))
    if "usd" in args:
        return Decimal(str(args["usd"]))
    return Decimal("0")


async def _ensure_request(
    session: AsyncSession, state: WorkflowState, idem: str
) -> ApprovalRequest:
    existing = (
        await session.execute(
            select(ApprovalRequest).where(ApprovalRequest.idempotency_key == idem)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    timeout = datetime.now(UTC) + timedelta(seconds=int(state.get("approval_timeout_s") or 86400))
    row = ApprovalRequest(
        work_item_id=UUID(state["work_item_id"]),
        venture_id=UUID(state["venture_id"]),
        action_class=str(state.get("proposed_action")),
        args=dict(state.get("action_args") or {}),
        idempotency_key=idem,
        timeout_at=timeout,
    )
    session.add(row)
    await session.flush()
    return row


async def _decide(
    session: AsyncSession,
    request_id: UUID,
    decision: str,
    edited_args: dict[str, Any] | None,
    reason: object,
) -> None:
    existing = (
        await session.execute(
            select(ApprovalDecision).where(ApprovalDecision.request_id == request_id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return
    session.add(
        ApprovalDecision(
            request_id=request_id,
            decision=decision,
            edited_args=edited_args,
            reason=None if reason is None else str(reason),
        )
    )


async def _record_handoff(
    session: AsyncSession,
    state: WorkflowState,
    *,
    from_agent: str,
    to_agent: str,
    status: str,
    sent: dict[str, Any],
    received: dict[str, Any] | None,
    diff: list[dict[str, Any]],
) -> None:
    session.add(
        HandoffEvent(
            name=f"handoff.{from_agent}.{to_agent}",
            venture_id=UUID(state["venture_id"]),
            work_item_id=UUID(state["work_item_id"]),
            from_agent=from_agent,
            to_agent=to_agent,
            status=status,
            sent_hash=payload_hash(sent),
            received_hash=None if received is None else payload_hash(received),
            sent_payload=sent,
            received_payload=received,
            diff=diff,
            trace_id=str(state["trace_id"]),
        )
    )


def _annotate_handoff(
    span: Any,
    state: WorkflowState,
    from_agent: str,
    to_agent: str,
    sent: dict[str, Any],
    received: dict[str, Any] | None,
    status: str,
) -> None:
    span.set_attribute("gen_ai.operation.name", "invoke_workflow")
    span.set_attribute("handoff.from", from_agent)
    span.set_attribute("handoff.to", to_agent)
    span.set_attribute("payload_sent_hash", payload_hash(sent))
    span.set_attribute("payload_received_hash", "" if received is None else payload_hash(received))
    span.set_attribute("handoff.status", status)
    span.set_attribute("venture.id", str(state["venture_id"]))
    span.set_attribute("work_item.id", str(state["work_item_id"]))
