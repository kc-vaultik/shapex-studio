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
  → builder, unless the action is already a gated spend / send / scale / kill / raise
  → verifier ("refute this" plus a rubric the builder never sees)
  → approval interrupt for those gated actions
  → write completion receipt
  → await acknowledgement
```

A gated action the operator already specified skips the model and opens the interrupt directly. That is how a venture with a $0 cash cap can still ask for a cap change, a send, a scale, or a kill. A positive estimate against a $0 cap is rejected before a work item exists.

A work item becomes `done` only after a second write sets `acknowledged_at` on its `CompletionReceipt`. Until then it is `completing` and its budget hold is not free capacity.

Every tool call, including the fake model, goes through the policy gateway: identity, allow-list, `SELECT … FOR UPDATE` reserve, environment policy, then staged approval. `live_trade`, `place_order`, and production payment tools cannot be registered. Timeouts become `hold`, never an automatic approve.

Tokens are stored as facts on `cost_events`. USD is computed from `model_prices`. The default model is `FakeChatModel` (`AIPOS_FAKE_LLM=1`). Setting the flag to `0` calls Anthropic or OpenAI with the key in the environment. `AIPOS_ENV=prod` refuses the fake model, a weak API key, and a missing provider key. Live trades stay unregisterable.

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
| `AIPOS_FAKE_LLM` | `1` (default) uses the scripted model. `0` calls the live provider. Prod requires `0`. |
| `AIPOS_RUN_INLINE` | `1` runs the graph inside the API. Compose sets `0` and lets the worker poll. |
| `AIPOS_OTLP_ENDPOINT` | Optional OTLP HTTP endpoint, for example Phoenix at `http://127.0.0.1:6006/v1/traces`. |
| `AIPOS_TRACE_FILE` | JSONL span export. Always written, even if OTLP is down. |
| `AIPOS_SEED_DEMO` | `0` (default). `1` loads four sample ventures and one pending approval. Pytest forces this off. |
| `AIPOS_PHOENIX_UI` | Base URL the console uses for trace links. Default `http://127.0.0.1:6006`. |
| `AIPOS_API_URL` | Used by the console server to reach FastAPI. Default `http://127.0.0.1:8000`. |
| `AIPOS_REGISTRY_FILE` | Path to `ventures.yaml`. Loaded on boot when demo seed is off. Pytest forces this empty. |

Dev and tests do not need a provider key. A live deployment does. The exact list is in [Go live](#go-live).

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
- Operator console: portfolio board, unit page, registry (add or import), approval queue, and ops view.
- Real registry in `ventures.yaml`. Nyumba, ShapeX AutoTrader, and Typedrail run a daily loop. Every other discovered unit is on hold with the loop off. Every monthly cash cap is an explicit `0` until an approved raise. Proposed goals and kill criteria stay drafts until confirmed in the console. Typedrail's product repo URL is empty until the operator sets it.
- Connectors for GitHub, HTTP uptime, Stripe (read-only), Google Workspace, and local CSV/JSON ledgers. Missing credentials record `not_connected` and write no facts.
- Scheduler: ingest, code evaluation of active kill criteria, and a weekly allocation note that does not move money. Inactive units are not selected.

## Go live ($0)

Checked against the vendor docs on 2026-12-08. Do not commit filled secrets. Cash caps stay `$0` until you approve a raise in the console. Leave `AIPOS_GLOBAL_COST_CAP_USD` empty if Gemini calls should be allowed; `0` denies every model call. Confirming a proposed goal or kill criterion is a separate audited confirm and does not spend.

### Free-tier limits

**Neon Free** ([plans](https://neon.com/docs/introduction/plans), [FAQ](https://neon.com/faqs/free-plan-limits-and-quotas), last updated 1–3 Dec 2026). $0/month. 100 projects, 10 branches per project. 100 CU-hours of compute per project per month (a 0.25 CU compute, about 1 GB RAM, for about 400 hours). Autoscaling up to 2 CU (about 8 GB RAM). Scale to zero after 5 minutes of inactivity, and that cannot be turned off. Storage is 1 GB per project and 20 GB across the account. Public network transfer is 5 GB per project per month. Instant restore history is 6 hours, capped at 1 GB of changes, and there is 1 manual snapshot. Compute and transfer reset monthly; storage does not. Hitting the CU-hour or transfer cap suspends that project's compute until the next period or an upgrade. Data is not deleted. Writes that would push a project past 1 GB fail. Every connection must use SSL ([secure connections](https://neon.com/docs/connect/connect-securely)). Use the pooled host (`-pooler`, PgBouncer transaction mode) for the API and the direct host for Alembic and the LangGraph checkpointer ([connection pooling](https://neon.com/docs/connect/connection-pooling)). The pooler does not support session advisory locks, prepared statements, or `LISTEN`/`NOTIFY`.

**Render Free web service** ([Deploy for Free](https://render.com/docs/free)). $0, and Render says not to use it for production. The free compute plan is 0.1 CPU and 512 MB RAM. The instance spins down after 15 minutes without inbound HTTP or WebSocket traffic and takes about one minute to spin back up. Spun-down time does not consume the workspace's 750 Free instance hours per calendar month. Hours do not roll over; using them all suspends every free web service until next month. The filesystem is ephemeral. Render may restart the service at any time. Outbound bandwidth and build-pipeline minutes have a monthly included amount shown on the Billing page; without a payment method, exceeding bandwidth suspends free services for the rest of the month, and exceeding pipeline minutes disables new builds. Outbound SMTP ports 25, 465, and 587 are blocked. Free Render Postgres expires 30 days after creation and is not the database for this path.

**Vercel Hobby** ([Hobby plan](https://vercel.com/docs/plans/hobby), [pricing](https://vercel.com/pricing)). $0/month. Included each period: 100 GB Fast Data Transfer, 10 GB Fast Origin Transfer, 1,000,000 CDN requests, 1,000,000 function invocations, 4 CPU-hours of active CPU, and 360 GB-hours of provisioned memory. Exceeding an included limit pauses that feature until about 30 days have passed. Hobby cannot buy overage.

**Gemini Developer API free tier** ([pricing](https://ai.google.dev/gemini-api/docs/pricing), [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai)). `gemini-3.8-flash` and `gemini-4-hydrogen` list input and output as free of charge, and free-tier prompts are used to improve Google's products. Grounding with Google Search is not on the free tier for those models. Rate limits are requests per minute, tokens per minute, and requests per day, applied per project, not per key. Requests per day reset at midnight Pacific time. The free tier has no spend cap (the paid tiers do). The rate-limit page does not publish one RPM/RPD number for `gemini-3.8-flash`; it says the live numbers are in AI Studio and are not guaranteed. A 429 means a limit was hit. This build queues model calls one at a time and retries 429 and 503 with backoff.

Groq's free tier is the same OpenAI-compatible client with `AIPOS_LLM_PROVIDER=groq` and `AIPOS_LLM_BASE_URL=https://api.groq.com/openai/v1`. Set `AIPOS_LLM_MODEL` to a model id Groq currently lists as free. This repo does not pin a Groq quota.

### $0 checklist

1. Create a Neon account. Prefer **Sign in with GitHub**. New project, Postgres 16. On the Connect dialog, copy both strings with SSL on (`sslmode=require` is already in the console string).
2. Create a Render account. Prefer **Sign in with GitHub**. New Blueprint, point it at this repository, and use the root `render.yaml`. The service is a free Docker web service. Migrations run on boot (`scripts/entrypoint.sh`). `GET /health` does not touch the database, so a cold start can answer it before Neon wakes. `GET /ready` does touch the database.
3. In the Render service environment, paste:
   - `DATABASE_URL` = the Neon **pooled** URL (`-pooler` in the host). Either `postgresql://` or `postgresql+psycopg://` is accepted. `sslmode=require` is added if the host is `neon.tech` and it is missing.
   - `AIPOS_DIRECT_URL` = the Neon **direct** URL (no `-pooler`). Alembic and the LangGraph checkpointer use this, not the pooler.
   - `AIPOS_API_KEY` = at least 24 characters, not `change-me`, `dev-local-key`, `test-key`, `password`, `secret`, or `aipos`.
   - `AIPOS_GEMINI_API_KEY` = a key from [Google AI Studio](https://aistudio.google.com/). Create the AI Studio project with the same Google account you use for GitHub if you want one identity. Do not add a billing account if you want to stay on the free tier.
   The blueprint already sets `AIPOS_ENV=prod`, `AIPOS_FAKE_LLM=0`, `AIPOS_SEED_DEMO=0`, `AIPOS_REGISTRY_FILE=ventures.yaml`, `AIPOS_RUN_INLINE=1`, `AIPOS_SCHEDULER=external`, `AIPOS_LLM_PROVIDER=gemini`, `AIPOS_LLM_MODEL=gemini-3.8-flash`, and `AIPOS_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`.
4. Deploy. Copy the service URL, for example `https://aipos-api.onrender.com`. The first request after 15 idle minutes takes about a minute while the free instance wakes, and Neon may also spend a few seconds leaving scale-to-zero.
5. Create a Vercel account. Prefer **Sign in with GitHub**. Import this repository. Set the project **Root Directory** to `ai-pos/apps/web` (Hobby). Framework preset: Next.js. Environment variables for Production:
   - `AIPOS_API_URL` = the Render URL, no trailing path
   - `AIPOS_API_KEY` = the same key as Render
   - `AIPOS_ENV` = `prod` (this makes the session cookie `Secure`)
6. After this branch is on the repository's default branch, add these GitHub Actions secrets (repository **Settings → Secrets and variables → Actions**). The cron workflow does not run from a pull-request branch.
   - `AIPOS_API_URL` = the same Render URL
   - `AIPOS_API_KEY` = the same API key
   `.github/workflows/ai-pos-schedule.yml` calls `POST /schedule/daily` at 12:15 UTC every day and `POST /schedule/weekly` at 12:30 UTC on Mondays. The script retries through cold-start HTTP 502/503/504 for about two minutes. A second trigger the same day or week returns `ran: []` and does not run the loop again.
7. Open the Vercel URL and sign in with `AIPOS_API_KEY`. The active loops are Nyumba, ShapeX AutoTrader, and Typedrail. Their goals and kill dates stay drafts until you confirm them. Typedrail's product repo URL stays empty until you set it on the unit page.

Optional secrets, still empty on the $0 path. Connectors record `not_connected` and write no facts until the matching value exists:

| Secret | Unlocks |
|---|---|
| `AIPOS_GITHUB_TOKEN` | Repo issues, pull requests, and the latest workflow for repos on a unit |
| `AIPOS_GITHUB_APP_ID` and `AIPOS_GITHUB_APP_PRIVATE_KEY` | Recorded only. Install webhooks are not subscribed |
| `AIPOS_STRIPE_SECRET_KEY` | Read-only subscriptions and MRR. Typedrail must not use the Vaultik account |
| `AIPOS_POLAR_ACCESS_TOKEN` | Read-only paid Polar orders |
| `AIPOS_CLOUDFLARE_API_TOKEN` | Recorded only. Workers analytics are not queried |
| `AIPOS_GROQ_API_KEY` | Groq instead of Gemini. Also set `AIPOS_LLM_PROVIDER=groq` and `AIPOS_LLM_MODEL` |
| `AIPOS_LLM_API_KEY` plus `AIPOS_LLM_BASE_URL` | Any other OpenAI-compatible host. Set `AIPOS_LLM_PROVIDER=openai_compatible` |
| `AIPOS_SLACK_WEBHOOK` | Loop notifications. Render free blocks outbound SMTP, so email is not the live channel |

### Paid alternatives

`ai-pos/fly.toml` and `ai-pos/railway.toml` still describe a paid API host. They are not the $0 path. On those hosts you may set `AIPOS_SCHEDULER=inline` if the process stays up, and you still want `AIPOS_DIRECT_URL` when the database is Neon.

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
