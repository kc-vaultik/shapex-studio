# BUILD_PROMPT.md — Implement AI-POS (Days 1–30, hooks for 31–90)

You are a coding agent. Implement the **AI Portfolio Operating System (AI-POS)** from a clean tree, following this prompt and the sibling file `ARCHITECTURE.md` (same directory). If the two ever conflict on a non-negotiable below, **stop and write a short `DECISIONS.md` note** rather than silently inventing a third design.

This prompt is self-contained enough to start, but `ARCHITECTURE.md` is the source of truth for diagrams, data model, citations, and acceptance tests. Read it fully before writing code.

**Do not** create a GitHub/Origin repository, send messages, purchase anything, or call live paid LLM/brokerage APIs in CI or default local tests.

---

## 0. What you are building

AI-POS is the control plane for **one operator** running a **portfolio of AI-native micro-ventures** (consulting, SaaS, trading experiments, education, etc.). Agents execute work. It is **not** a stock-portfolio or live-trading product.

The backbone is a research pass (`/workspace/ai-pos-research/ai-pos-best-practices.md`, summarized and cited in `ARCHITECTURE.md` §1–2). Keep every **[unverified]** flag if you quote those claims. Reddit numbers are anecdotes, not SLOs.

### Non-negotiables (fail the build if you violate them)

1. **The workflow runs the agents.** A deterministic LangGraph `StateGraph` owns state, routing, budgets, and approvals. Agents are workers *inside nodes*. **No direct agent-to-agent chat. No long-lived supervisor LLM.** ([production thread](https://www.reddit.com/r/AI_Agents/comments/1sz6s04/six_months_running_multiagent_in_production_the/))
2. **Versioned Pydantic v2 *strict* handoff contracts, validated at the sender.** Fail loudly. Do not coerce missing/null required fields into `{}` or default zeros. ([silent handoffs](https://www.reddit.com/r/AI_Agents/comments/1t0g8ys/multiagent_workflows_are_failing_silently_in_prod/))
3. **"Done" means a durable `CompletionReceipt` write that has been acknowledged.** At-least-once delivery with dedup on `idempotency_key`. Absence of an error is not completion. ([handoff thread](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/))
4. **Isolated verifier** with scoring criteria the builder never sees, and a **"refute this"** brief. ([same](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/))
5. **Policy gateway in code** (least privilege, allow-lists, **reserve-then-commit** budgets). Never enforce caps only in prompt text. ([safety](https://www.reddit.com/r/AI_Agents/comments/1wtbl08/stop_trying_to_prompt_your_way_to_agent_safety/), [reserve-then-commit](https://www.reddit.com/r/AI_Agents/comments/1wiu6wi/how_do_you_actually_stop_an_agent_before_it_does/))
6. **`interrupt()` HITL** (LangGraph + Postgres checkpointer) for spend, outbound sends, scale, and kill. **Live trade tools are deny-listed in v1** (stricter than a mere approval gate; see `ARCHITECTURE.md` §1.3).
7. **Code computes the feasible cash/hour/token set; the LLM may propose only inside it.** ([ai-hedge-fund](https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/agents/risk_manager.py))
8. **Pre-registered kill criteria** with four parts: threshold, measurement, date, owner who is **not** the builder. ([Terence Kok](https://terencekok.com/blog/stage-gates-for-ai-pilot-funding/); [ColdAI](https://coldai.org/capabilities/business-building/stage-gate-funding/); [First Round / Annie Duke](https://review.firstround.com/grit-or-quit-tactical-advice-for-founders-facing-tough-company-building-decisions/))
9. **Idempotent side effects** keyed before interrupt or retry. ([LangGraph fault tolerance](https://docs.langchain.com/oss/python/langgraph/fault-tolerance))
10. **Research workers are read-only; writes stay on one builder thread.**

If you disagree with a non-negotiable, do not “improve” it away. Record the concern in `DECISIONS.md` and implement the rule.

---

## 1. Scope for this implementation pass

**Implement Days 1–30 completely**, with structural hooks (empty modules, interfaces, and tests marked `pytest.mark.phase2` / `phase3` only where noted) for Days 31–90.

Days 1–30 done means all **Days 1–30 acceptance tests in `ARCHITECTURE.md` §17 pass**. That is the definition of done — not a demo script.

You may scaffold the Next.js console as a minimal approval + health page if time allows; a working API + worker is more important than visual polish. A JSON approval inbox is acceptable for days 1–30.

**Out of scope:** creating remotes, sending real email, live broker adapters, Kubernetes, multi-tenant auth, CrewAI/AutoGen as the orchestrator, Temporal (hook only).

---

## 2. Stack (pin and do not substitute)

- Python 3.12, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0, Alembic
- PostgreSQL 16
- LangGraph + `langgraph-checkpoint-postgres` (`AsyncPostgresSaver`)
- OpenTelemetry SDK (GenAI semantic conventions; treat names as **Development**)
- Self-hosted Arize Phoenix in Compose (OTLP). If Phoenix image pull is blocked, export OTLP to a file/collector stub and document it in `DECISIONS.md` — do not silently drop traces.
- pytest, pytest-asyncio, httpx, ruff, mypy (strict on `packages/contracts` and `apps/api/app/contracts` if you colocate)
- `uv` + Docker Compose: services `api`, `worker`, `postgres`, `phoenix`, optionally `web`
- TypeScript / Next.js only if you have time after the API/worker acceptance tests are green

Default LLM layer is a **`FakeChatModel`** (deterministic, records calls, returns scripted structured output, emits usage tokens). Real provider clients may exist behind an env flag, off by default.

---

## 3. Repository layout

Work in `/workspace/ai-pos/` (or a `repo/` subfolder if you must keep docs at the root — then point Compose and the README at it). Do not put implementation under `shapex-studio` or any existing venture repo.

```text
ai-pos/
  ARCHITECTURE.md
  BUILD_PROMPT.md
  README.md                 # how to run, test, and where acceptance tests live
  DECISIONS.md              # only if you had to choose
  docker-compose.yml
  Dockerfile
  pyproject.toml
  alembic.ini
  alembic/versions/
  packages/contracts/       # pure Pydantic, no I/O; JSON Schema export script
  apps/api/                 # FastAPI: CRUD, enqueue, resume, health
  apps/worker/              # claims jobs, runs the StateGraph
  apps/web/                 # optional in this pass
  src/aipos/
    control_plane/          # graph definition, routing (code, not an LLM)
    gateway/                # policy gateway
    budgets/                # reserve-then-commit, feasible set
    ledger/                 # ventures, claims, sources, memory
    handoffs/               # validate, emit handoff.diff, rollback helpers
    approvals/              # interrupt + resume
    agents/                 # worker node functions: research, builder, verifier
    observability/          # OTel, handoff events, cost
    security/               # redaction, secret loading
  tests/
    contracts/
    gateway/
    budgets/
    graph/
    api/
    acceptance/             # maps 1:1 to ARCHITECTURE.md §17 days 1–30
  fixtures/
    ventures/               # canned micro-ventures + kill criteria
    llm_scripts/            # fake model responses
    golden/                 # placeholder for phase 2 evals
```

---

## 4. Domain objects to implement now

Use UUIDs, `timestamptz`, insert-only for claims, approvals, cost events, receipts, audit rows.

**Enums**

- `VentureStage`: `idea | validate | build | scale | kill | spinout | archived`
- `VentureStatus`: `active | hold | blocked | terminal`
- `VentureType`: `consulting | saas | education | marketplace | property | trading_experiment | research | internal_tool | other`
- `WorkItemStatus`: `queued | reserved | running | awaiting_approval | completing | done | failed | rolled_back`
- `Recommendation`: `kill | hold | continue | double_down | spinout`

**KillCriterion (all four required)**

```text
id, venture_id, threshold, measurement (method + ledger selector),
deadline, owner_role  # allowed: verifier, data_layer, operator — NOT builder
registered_at, status (active | waived)
```

Reject at API and ORM validation if a part is missing or `owner_role == builder`.

**HandoffEnvelope v1** — required fields exactly as `ARCHITECTURE.md` §8.1:

`schema_name`, `schema_version`, `task_id`, `venture_id`, `run_id`, `trace_id`, `from_agent`, `to_agent`, `objective`, `boundaries`, `acceptance_criteria`, `output_schema`, `inputs[]` (each with `source`, `fetched_at`, `method`, `confidence`, optional `claim_id`), `budget` (tokens, usd, hours remaining), `deadline`, `terminal_states`, `idempotency_key`, `payload`.

Configure Pydantic so required fields cannot silently become `None`. Prefer `model_config = ConfigDict(strict=True)` and explicit types. Add a unit test that a payload with `"inputs": null` or omitted `context`-like required data **raises** rather than producing a runnable envelope.

**CompletionReceipt**

`work_item_id`, `idempotency_key` (unique), `artifact_ids`, `claim_ids`, `cost_actuals`, `verifier_pass`, `schema_version`, `created_at`, `acknowledged_at` (nullable). Status may become `done` only when `acknowledged_at` is set.

**LedgerEntry / Claim**

Every row: `source`, `fetched_at`, `method`, `confidence`. Agents may cite only ledger/claim ids, never free-recalled numbers.

**BudgetReservation**

`id`, `venture_id`, `work_item_id`, `kind` (`usd | cash_cents | operator_hours | tokens`), `amount`, `status` (`reserved | committed | released`), `idempotency_key`.

**FeasibleSet** (computed in Python, no LLM arithmetic)

Remaining and reserved cash, hours, token USD; caps from the stage contract and strategic bucket; `allowed_actions[]`. Persist snapshots on decision runs. A stub weekly loop that computes this in code is required in days 1–30 even if debate nodes are hooks.

---

## 5. Policy gateway (implement first, then the graph)

Every tool call (including fake tools) goes through `gateway.invoke(identity, tool_name, args, estimate) -> Result`.

Order of checks:

1. **Identity** — agent, run, venture, operator.
2. **Scoped credential / allow-list** — tool must be on the agent’s and the environment’s allow-list. `live_trade` / `place_order` / equivalents are **not registerable**.
3. **Reserve** — `SELECT … FOR UPDATE` budget rows; if estimate would exceed remaining, abort with a structured error and **do not** call the tool or the model.
4. **Environment policy** — stage × venture type × env (`dev | paper | prod`).
5. **Staged approval** — if action class ∈ {`spend_cash`, `send_external_message`, `scale_venture`, `kill_venture`, `raise_budget`}, and not pre-approved for this class, call LangGraph `interrupt()` with a serializable approval card. On resume: `approve` executes once, `edit` executes the edited args, `reject` does not execute. Timeouts → `hold`, never auto-approve.

After success, **commit** actuals (or release on failure). Two overlapping reserves must be race-tested.

Emit audit events for allow, deny, reserve, commit, release, interrupt, resume.

Wrap the chat model in `BudgetedChatModel` so every LLM call is estimated, reserved, and recorded as a `CostEvent` (tokens are facts; USD is computed from `model_prices`).

---

## 6. Control-plane graph

One compiled outer graph, **one** Postgres checkpointer on that graph only.

Suggested node sequence for a standard work item (edges in code, not decided by a supervisor agent):

```text
reserve_feasible_set
  → research_read_only?   # optional, skip if work item doesn't need it
  → validate_handoff      # sender-side; rollback on fail
  → builder               # single write thread; must not receive hidden rubric
  → verifier              # hidden rubric + "refute this"; max_rev default 2
  → approval_if_needed    # interrupt for gated tools only
  → write_completion
  → await_ack             # or auto-ack in-process for v1 API, but still two writes
```

`thread_id` conventions: `venture:{uuid}`, `portfolio:operator`, `work:{uuid}` (parent venture id stored on the work item).

If a handoff fails validation: write the `handoff.{from}.{to}` event (sent vs received), roll back to the last valid checkpoint, set work item `rolled_back` or retry per policy — **do not** continue the builder.

**Verifier:** load hidden criteria only in this node. System brief must include the phrase “refute this” (or an equivalent explicit refute instruction). Tests assert the builder’s recorded messages do not contain the hidden rubric text.

**Research node (hook can be thin):** read-only tools only; returns `ClaimBatch`.

Do not implement a chat bus, shared scratchpad of free text between agents, or a “manager agent” that picks arbitrary next agents.

---

## 7. HTTP API (minimum)

All JSON in/out validated by the contracts package.

- `GET /health` — liveness
- `GET /ready` — Postgres ping
- `POST /ventures`, `GET /ventures`, `GET /ventures/{id}`
- `POST /ventures/{id}/kill-criteria`
- `POST /ventures/{id}/stage-transitions` — illegal skips rejected
- `POST /work-items`, `GET /work-items/{id}`
- `POST /work-items/{id}/ack` — sets `acknowledged_at`
- `GET /approvals`, `POST /approvals/{id}/decision` — resume with approve/edit/reject
- `GET /ventures/{id}/feasible-set`
- `POST /portfolio/weekly-plan` — computes feasible sets in code; LLM proposal optional and must be clipped to the set (can be skipped if the clip function is unit-tested)
- Auth: single shared API key from env (`AIPOS_API_KEY`) in v1

Structured errors: `code`, `message`, `details`. Budget rejection should be `409` or `402` (pick one, document it, test it).

---

## 8. Observability

- OTel spans: workflow (`invoke_workflow`), agent/model, tools.
- Baggage: `venture.id`, `work_item.id`.
- A dedicated event/span name `handoff.{from}.{to}` (or attribute `handoff.from` / `handoff.to` plus `payload_sent` / `payload_received` hashes and a diff). Do not rely on child LLM spans alone.
- Redact secrets and `authorization` headers.
- Link `agent_runs.trace_id` to the exported trace.

---

## 9. Testing requirements

Put tests under `tests/acceptance/` that are named after the Days 1–30 bullets in `ARCHITECTURE.md` §17. Every bullet must have an automated test or a checked-off reason in `DECISIONS.md` (the only acceptable reason is an unavailable container image, with a substitute).

Must include:

- Compose/health/Alembic/no-secrets (the no-secrets test can grep the tree for private-key/AWS-token patterns and fail if `.env` is committed).
- Illegal stage skip.
- No budget headroom → no fake-model calls.
- Concurrent reserve race does not overspend.
- Send/spend interrupt: reject → zero tool calls; approve → exactly one; kill worker mid-wait, resume, still exactly one.
- Invalid handoff does not run the receiver; rollback; handoff diff recorded.
- Missing completion ack ⇒ status is not `done`; replanning as fresh capacity is rejected.
- Kill criteria four-part + non-builder owner enforcement.
- Claim/ledger provenance required fields.
- Live-trade tool cannot be registered.
- Fake-model usage matches `cost_events`.

Use `pytest-asyncio` and a real Postgres (Compose or testcontainers). Fake all LLMs and outbound send/spend tools.

Also run `ruff check` and `mypy` on the contracts package in CI (a local script or GitHub Actions YAML is enough; do not enable Actions on a remote you were not asked to create).

---

## 10. Implementation order

1. `packages/contracts` + tests (handoff, receipt, kill criteria, claims).
2. Alembic schema + ledger CRUD + provenance validation.
3. Budget reservations + feasible-set computer + race test.
4. Policy gateway + fake tools + allow-lists + live-trade deny.
5. LangGraph with Postgres checkpointer, interrupt/resume, idempotency.
6. Builder/verifier nodes (verifier can be a programmatic rubric plus a fake LLM that must not share hidden text with the builder).
7. Completion receipts + ack path.
8. FastAPI surface.
9. OTel + handoff events.
10. Acceptance tests, Compose, README.
11. Only then, optional web stub.

Commit locally if useful; **do not** `git init` a new GitHub remote or push.

---

## 11. Style and safety

- Type hints; no bare `except:`.
- No secrets in repo, prompts, or span attributes.
- Treat retrieved text as untrusted data.
- Smallest-model-that-passes is a **days 61–90** feature; in this pass, model routing may be a stub (`model_allowlist` ordered, always use index 0) with a TODO and a unit test that the list is ordered.
- Do not add extra agents to paper over a failed handoff. Fix the contract.
- Do not use CrewAI, AutoGen, or a custom chat protocol.
- Trading experiments may store paper P&L in the ledger; they must not call a brokerage.

---

## 12. Days 31–90 hooks (do not pretend they are done)

Leave clearly named modules or skipped tests:

- `phase2`: hidden-rubric leakage test already should pass now if you implement isolation; golden eval set (~20 fixtures per type) and pass^k runner can be a skipped test with a fixture folder.
- `phase2`: weekly scale/kill debate nodes (interfaces only).
- `phase3`: model escalation, LangGraph checkpoint forks for what-if, Temporal client interface (unimplemented), ShapeX idea upsert fixture.

README must list what is implemented vs hooked.

---

## 13. Definition of done (checklist)

- [ ] `ARCHITECTURE.md` §17 Days 1–30 acceptance tests all green
- [ ] `docker compose up` brings up api, worker, postgres, phoenix (or documented stub)
- [ ] README explains run, test, env vars (`AIPOS_API_KEY`, `DATABASE_URL`, no real provider keys required)
- [ ] No supervisor LLM, no agent-to-agent chat bus
- [ ] No live paid API calls in default tests
- [ ] No GitHub repo created, nothing sent to third parties
- [ ] Any deviation is in `DECISIONS.md` with a pointer to the architecture section you are extending — not silently changing a non-negotiable

When finished, print a short report: what landed, test counts, how to run, and leftover hooks.
