"""Claim queued jobs with SKIP LOCKED and run the StateGraph.

Approvals resume through the API, which shares the Postgres checkpointer.
This process also answers a localhost health probe so Compose can mark it healthy.
"""

import asyncio
import logging
import os
import time
from uuid import uuid4

from sqlalchemy import text

from aipos.autonomy.scheduler import run_due
from aipos.context import set_runtime
from aipos.control_plane.runner import claim_next_job, start_work_item
from aipos.runtime import AppRuntime

logger = logging.getLogger("aipos.worker")

WORKER_ID = os.getenv("AIPOS_WORKER_ID", f"worker-{uuid4().hex[:8]}")
POLL_S = float(os.getenv("AIPOS_POLL_S", "1"))
HEALTH_PORT = int(os.getenv("AIPOS_WORKER_HEALTH_PORT", "8001"))


async def _health(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        await reader.read(1024)
        body = b'{"status":"ok"}'
        header = (
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
            + str(len(body)).encode()
            + b"\r\nConnection: close\r\n\r\n"
        )
        writer.write(header + body)
        await writer.drain()
    finally:
        writer.close()
        await writer.wait_closed()


async def serve_health() -> None:
    server = await asyncio.start_server(_health, "0.0.0.0", HEALTH_PORT)
    async with server:
        await server.serve_forever()


async def loop(runtime: AppRuntime) -> None:
    set_runtime(runtime)
    last_schedule = 0.0
    while True:
        async with runtime.session_factory() as session:
            async with session.begin():
                job = await claim_next_job(session, WORKER_ID)
                work_item_id = job.work_item_id if job is not None else None
        if work_item_id is None:
            now = time.monotonic()
            if runtime.settings.runs_inline_scheduler and now - last_schedule >= 60:
                last_schedule = now
                try:
                    await run_due(runtime)
                except Exception:
                    logger.exception("schedule loop failed")
            await asyncio.sleep(POLL_S)
            continue
        try:
            await start_work_item(runtime, work_item_id)
        except Exception:
            logger.exception("work item %s failed", work_item_id)
            async with runtime.session_factory() as session:
                async with session.begin():
                    await session.execute(
                        text("UPDATE job_queue SET status = 'failed' WHERE work_item_id = :id"),
                        {"id": work_item_id},
                    )
            # The next poll continues. The exception is not swallowed silently:
            # the job row records the failure for the operator.
            continue


async def main() -> None:
    runtime = await AppRuntime.open()
    try:
        await asyncio.gather(serve_health(), loop(runtime))
    finally:
        await runtime.aclose()


if __name__ == "__main__":
    asyncio.run(main())
