# AI-POS

AI-POS is the control plane for **one operator** running a portfolio of AI-native micro-ventures (consulting, SaaS, trading experiments, education, and the rest). Agents do the work. The workflow owns routing, budgets, and approvals.

This tree is Days 1–30: ledger, handoff contracts, a deterministic LangGraph control plane with Postgres checkpointing, a code-enforced policy gateway, and OpenTelemetry traces. It is not a brokerage and it does not send email or spend real money.

The architecture write-up is [ARCHITECTURE.md](ARCHITECTURE.md). The build scope is [BUILD_PROMPT.md](BUILD_PROMPT.md). Research notes, including every **[unverified]** flag, are in [docs/ai-pos-best-practices.md](docs/ai-pos-best-practices.md). Choices that extend the spec are in [DECISIONS.md](DECISIONS.md).

## How it is put together

A `StateGraph` is the only orchestrator. There is no supervisor model and no agent-to-agent chat. Research, builder, and verifier are functions inside nodes.

```text
reserve feasible set
  → research (optional, read-only)
  → validate handoff (sender side; rollback on failure)
  → builder (single write thread, no hidden rubric)
  → verifier ("refute this" plus a rubric the builder never sees)
  → approval if the action spends, sends, scales, or kills (LangGraph interrupt)
  → write completion receipt
  → await acknowledgement
```

A work item becomes `done` only after a second write sets `acknowledged_at` on its `CompletionReceipt`. Until then it is `completing` and its budget hold is not free capacity.

Every tool call, including the fake model, goes through the policy gateway: identity, allow-list, `SELECT … FOR UPDATE` reserve, environment policy, then staged approval. `live_trade`, `place_order`, and production payment tools cannot be registered. Timeouts become `hold`, never an automatic approve.

Tokens are stored as facts on `cost_events`. USD is computed from `model_prices`. The default model is `FakeChatModel` (`AIPOS_FAKE_LLM=1`). Turning that flag off raises; this build does not call a paid provider.

## Layout

```text
packages/contracts/     strict Pydantic models and JSON Schema export
apps/api/               FastAPI
apps/worker/            SKIP LOCKED job loop
src/aipos/              graph, gateway, budgets, ledger, tracing
tests/acceptance/       ARCHITECTURE.md §17, Days 1–30
```

## Run

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), PostgreSQL 16. Docker Compose is the packaged path and also starts Phoenix.

```bash
cd ai-pos
cp env.example env.local   # or export the variables below
```

Environment:

| Variable | Purpose |
|---|---|
| `AIPOS_API_KEY` | Shared operator key. Sent as `X-API-Key` or `Authorization: Bearer`. |
| `DATABASE_URL` | SQLAlchemy URL, `postgresql+psycopg://…` |
| `AIPOS_CHECKPOINT_URL` | psycopg URL for `AsyncPostgresSaver`, `postgresql://…` |
| `AIPOS_ENV` | `dev`, `paper`, or `prod`. Default `dev`. |
| `AIPOS_FAKE_LLM` | `1` (default) uses the scripted model. |
| `AIPOS_RUN_INLINE` | `1` runs the graph inside the API. Compose sets `0` and lets the worker poll. |
| `AIPOS_OTLP_ENDPOINT` | Optional OTLP HTTP endpoint, for example Phoenix at `http://127.0.0.1:6006/v1/traces`. |
| `AIPOS_TRACE_FILE` | JSONL span export. Always written, even if OTLP is down. |

No `OPENAI_API_KEY`, Anthropic key, or brokerage secret is required.

Local Postgres (the URLs above), then:

```bash
uv sync
export DATABASE_URL=postgresql+psycopg://aipos:aipos@127.0.0.1:5432/aipos
export AIPOS_CHECKPOINT_URL=postgresql://aipos:aipos@127.0.0.1:5432/aipos
export AIPOS_API_KEY=dev-local-key
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another shell, with `AIPOS_RUN_INLINE=0` if the API should only enqueue:

```bash
uv run python -m worker.main
```

`GET /health` is liveness. `GET /ready` checks Postgres. Other routes require the API key.

With Docker:

```bash
docker compose up --build
```

That starts `postgres`, `phoenix`, `api` (port 8000), and `worker`. The API key in Compose is `dev-local-key`. Phoenix listens on port 6006. If the Phoenix image cannot be pulled, traces still land in `AIPOS_TRACE_FILE`; see DECISIONS.md.

## Test

```bash
# Postgres database aipos_test must exist and accept the URLs in scripts/ci.sh
./scripts/ci.sh
```

That runs ruff, `mypy --strict` on `packages/contracts`, and pytest. Acceptance tests live in `tests/acceptance/test_days_1_30.py` and map to ARCHITECTURE.md §17.

Export JSON Schema for the console:

```bash
uv run python -m contracts.export_schema
```

## What is implemented

- Venture registry, legal stage graph, and pre-registered kill criteria (threshold, measurement, deadline, non-builder owner).
- Claims and ledger rows that require `source`, `fetched_at`, `method`, and `confidence`.
- Handoff envelope v1, sender-side validation, `handoff.{from}.{to}` events with hashes and a diff, rollback to the last valid checkpoint.
- Reserve-then-commit budgets, feasible-set computation, and weekly-plan clipping.
- Policy gateway, fake tools, and a deny-list for live trades and production payments.
- LangGraph graph with one Postgres checkpointer, `interrupt()` for spend and send, idempotent tool keys, completion receipt plus ack.
- Isolated verifier brief that starts with “refute this”.
- OpenTelemetry spans (`invoke_workflow`, `chat`, handoff) with `venture.id` baggage and attributes.
- ShapeX idea-score adapter that does not import shapex-studio.

## What is only a hook (Days 31–90)

| Hook | Where |
|---|---|
| Golden eval set and pass^k CI gate | `fixtures/golden/`, `aipos.evals.passk`, skipped `phase2` test |
| Weekly scale/kill debate | `aipos.control_plane.debate.DebateNotImplemented` |
| Smallest-model escalation | `aipos.routing.models` always returns allow-list index 0 |
| Checkpoint what-if forks | `aipos.control_plane.whatif` |
| Temporal client | `aipos.integrations.temporal` |
| ShapeX live upsert | fixture only; adapter is pure |
| Operator console | not in this pass; the API is the inbox |

The verifier retry edge (`max_rev`) is implemented and covered by a `phase2` test. It is not the golden-set gate.
