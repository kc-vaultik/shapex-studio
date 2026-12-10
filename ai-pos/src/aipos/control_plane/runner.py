"""Runs one work item until it pauses for approval or reaches a terminal node."""

from typing import Any
from uuid import UUID, uuid4

from langgraph.types import Command
from opentelemetry import baggage, context, trace
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.context import reset_runtime, set_runtime
from aipos.errors import DomainError
from aipos.ledger.orm import Job, Venture, WorkItem, utcnow
from aipos.observability.tracing import get_tracer


def _config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


async def start_work_item(rt: Any, work_item_id: UUID) -> str:
    token = set_runtime(rt)
    try:
        async with rt.session_factory() as session:
            work = await session.get(WorkItem, work_item_id)
            if work is None:
                raise DomainError("WORK_ITEM_MISSING", "work item not found", status=404)
            venture = await session.get(Venture, work.venture_id)
            if venture is None:
                raise DomainError("VENTURE_MISSING", "venture not found", status=404)
            thread_id = work.thread_id
            operator_id = venture.operator_id
            venture_id = venture.id
            bucket = venture.bucket or ""
            initial = {
                "venture_id": str(work.venture_id),
                "work_item_id": str(work.id),
                "operator_id": str(operator_id),
                "objective": work.objective,
                "needs_research": work.needs_research,
                "proposed_action": work.proposed_action,
                "action_args": dict(work.action_args or {}),
                "public_acceptance_criteria": list(work.public_acceptance_criteria),
                "idempotency_key": work.idempotency_key,
                "force_invalid_handoff": bool(work.force_invalid_handoff),
                "max_rev": work.max_rev,
                "verifier_should_fail_times": work.verifier_should_fail_times,
                "estimated_usd": str(work.estimated_usd),
                "estimated_tokens": work.estimated_tokens,
                "estimated_hours": str(work.estimated_hours),
                "deadline": work.deadline.isoformat(),
                "approval_timeout_s": rt.settings.approval_timeout_s,
                "status": "running",
            }
        run_id = uuid4()
        span = get_tracer().start_span("invoke_workflow")
        span.set_attribute("gen_ai.operation.name", "invoke_workflow")
        span.set_attribute("venture.id", str(venture_id))
        span.set_attribute("work_item.id", str(work_item_id))
        span.set_attribute("gen_ai.conversation.id", str(run_id))
        ctx = trace.set_span_in_context(span)
        ctx = baggage.set_baggage("venture.id", str(venture_id), context=ctx)
        ctx = baggage.set_baggage("work_item.id", str(work_item_id), context=ctx)
        ctx = baggage.set_baggage("venture.bucket", bucket, context=ctx)
        trace_id = format(span.get_span_context().trace_id, "032x")
        initial["run_id"] = str(run_id)
        initial["trace_id"] = trace_id
        baggage_token = context.attach(ctx)
        try:
            async with rt.session_factory() as session:
                async with session.begin():
                    current = await session.get(WorkItem, work_item_id)
                    if current is None:
                        raise DomainError("WORK_ITEM_MISSING", "work item not found", status=404)
                    current.run_id = run_id
                    current.trace_id = trace_id
                    current.status = "running"
                    current.updated_at = utcnow()
                    job = (
                        await session.execute(
                            select(Job).where(Job.work_item_id == work_item_id).with_for_update()
                        )
                    ).scalar_one_or_none()
                    if job is not None and job.status == "queued":
                        job.status = "running"
                        job.locked_at = utcnow()
            await rt.graph.ainvoke(initial, _config(thread_id))
        finally:
            context.detach(baggage_token)
            span.end()
        return await _finalize(rt, work_item_id, thread_id)
    finally:
        reset_runtime(token)


async def resume_work_item(rt: Any, work_item_id: UUID, decision: dict[str, Any]) -> str:
    token = set_runtime(rt)
    try:
        async with rt.session_factory() as session:
            work = await session.get(WorkItem, work_item_id)
            if work is None:
                raise DomainError("WORK_ITEM_MISSING", "work item not found", status=404)
            thread_id = work.thread_id
            venture_id = str(work.venture_id)
        span = get_tracer().start_span("invoke_workflow")
        span.set_attribute("gen_ai.operation.name", "invoke_workflow")
        span.set_attribute("venture.id", venture_id)
        span.set_attribute("work_item.id", str(work_item_id))
        ctx = trace.set_span_in_context(span)
        ctx = baggage.set_baggage("venture.id", venture_id, context=ctx)
        ctx = baggage.set_baggage("work_item.id", str(work_item_id), context=ctx)
        baggage_token = context.attach(ctx)
        try:
            await rt.graph.ainvoke(Command(resume=decision), _config(thread_id))
        finally:
            context.detach(baggage_token)
            span.end()
        return await _finalize(rt, work_item_id, thread_id)
    finally:
        reset_runtime(token)


async def _finalize(rt: Any, work_item_id: UUID, thread_id: str) -> str:
    snap = await rt.graph.aget_state(_config(thread_id))
    if getattr(snap, "interrupts", ()):
        async with rt.session_factory() as session:
            async with session.begin():
                work = await session.get(WorkItem, work_item_id)
                if work is not None and work.status not in {"failed", "rolled_back", "done"}:
                    work.status = "awaiting_approval"
                    work.updated_at = utcnow()
                await _finish_job(session, work_item_id, "paused")
        return "awaiting_approval"
    values = snap.values or {}
    if values.get("handoff_rejected") or values.get("rolled_back"):
        await _rollback_checkpoint(rt, thread_id)
        async with rt.session_factory() as session:
            async with session.begin():
                await _finish_job(session, work_item_id, "done")
        return "rolled_back"
    async with rt.session_factory() as session:
        async with session.begin():
            await _finish_job(session, work_item_id, "done")
            work = await session.get(WorkItem, work_item_id)
            status = work.status if work is not None else "failed"
    return str(status)


async def _rollback_checkpoint(rt: Any, thread_id: str) -> None:
    config = _config(thread_id)
    target = None
    async for past in rt.graph.aget_state_history(config):
        values = past.values or {}
        if (
            values.get("last_valid_node")
            and not values.get("handoff_rejected")
            and not values.get("rolled_back")
        ):
            target = past
            break
    if target is None:
        return
    checkpoint_id = target.config["configurable"]["checkpoint_id"]
    await rt.graph.aupdate_state(
        target.config,
        {"rolled_back": True, "status": "rolled_back", "restored_checkpoint_id": checkpoint_id},
        as_node=str(target.values.get("last_valid_node") or "reserve_feasible_set"),
    )


async def _finish_job(session: AsyncSession, work_item_id: UUID, status: str) -> None:
    job = (
        await session.execute(select(Job).where(Job.work_item_id == work_item_id))
    ).scalar_one_or_none()
    if job is None:
        return
    job.status = status
    job.locked_at = utcnow()


async def claim_next_job(session: AsyncSession, worker_id: str) -> Job | None:
    stmt = (
        select(Job)
        .where(Job.status == "queued")
        .order_by(Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = (await session.execute(stmt)).scalar_one_or_none()
    if job is None:
        return None
    job.status = "running"
    job.locked_by = worker_id
    job.locked_at = utcnow()
    return job
