# AI-POS

AI-POS is the control plane for **one operator** running a portfolio of AI-native micro-ventures (consulting, SaaS, trading experiments, education, and the rest). Agents do the work. The workflow owns routing, budgets, and approvals.

This tree is the Days 1–30 control plane — ledger, handoff contracts, a deterministic LangGraph workflow with Postgres checkpointing, a code-enforced policy gateway, and OpenTelemetry traces — plus the operator console pulled forward from the Days 31–60 board. It does not place trades or send real email.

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
apps/web/               Next.js operator console
src/aipos/              graph, gateway, budgets, ledger, tracing
tests/acceptance/       ARCHITECTURE.md §17, Days 1–30
tests/console/          console endpoints and the approval gate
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
| `AIPOS_SEED_DEMO` | `1` loads four sample ventures and one real pending approval. Pytest forces this off. |
| `AIPOS_PHOENIX_UI` | Base URL the console uses for trace links. Default `http://127.0.0.1:6006`. |
| `AIPOS_API_URL` | Used by the console server to reach FastAPI. Default `http://127.0.0.1:8000`. |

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

### Operator console

With the API running and `AIPOS_SEED_DEMO=1` (so the sample portfolio and a pending send exist):

```bash
cd apps/web
npm ci
AIPOS_API_URL=http://127.0.0.1:8000 AIPOS_API_KEY=dev-local-key npm run dev
```

Open http://127.0.0.1:3000 and sign in with the same `AIPOS_API_KEY`. The key is checked on the server and stored only as an httpOnly session cookie.

The desk has four surfaces:

- **Portfolio** — stage, health, cash and hour bars (committed vs reserved vs cap), kill dates, freshness, alerts.
- **Unit** — goal, directives, priority, pause/resume, budget changes, scale/kill proposals, work and handoffs, verifier runs with Phoenix links, ledger sources.
- **Approvals** — pending interrupt cards. Approve, edit, or reject resumes the LangGraph run.
- **Ops** — in-flight and failed workflows, cost by venture and model, gateway denials, the audit log.

Budget changes, scale, and kill do not apply until the approval queue says so. Directives, goals, priority, and pause/resume are allow-listed gateway tools and show up in the audit log.

```bash
cd apps/web
AIPOS_API_KEY=test-key npx playwright test
```

That signs in and approves the seeded send. `./scripts/ci.sh` remains the Python suite. GitHub Actions runs both.

With Docker:

```bash
docker compose up --build
```

That starts `postgres`, `phoenix`, `api` (port 8000), `worker`, and `web` (port 3000). The API key in Compose is `dev-local-key`. Sign in at http://127.0.0.1:3000 with that key. Phoenix listens on port 6006. If the Phoenix image cannot be pulled, traces still land in `AIPOS_TRACE_FILE`; see DECISIONS.md.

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
- Operator console: portfolio board, unit page, approval queue, and ops view.

## What is only a hook (Days 31–90)

| Hook | Where |
|---|---|
| Golden eval set and pass^k CI gate | `fixtures/golden/`, `aipos.evals.passk`, skipped `phase2` test |
| Weekly scale/kill debate | `aipos.control_plane.debate.DebateNotImplemented` |
| Smallest-model escalation | `aipos.routing.models` always returns allow-list index 0 |
| Checkpoint what-if forks | `aipos.control_plane.whatif` |
| Temporal client | `aipos.integrations.temporal` |
| ShapeX live upsert | fixture only; adapter is pure |

The verifier retry edge (`max_rev`) is implemented and covered by a `phase2` test. It is not the golden-set gate.
