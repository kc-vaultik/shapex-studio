# AI Portfolio Operating System (AI-POS) — Architecture

**Version:** 0.2  
**Date:** 2026-12-06 (America/New_York)  
**Status:** Implementation-ready specification  
**Backbone:** [/workspace/ai-pos-research/ai-pos-best-practices.md](/workspace/ai-pos-research/ai-pos-best-practices.md) (Research Pass 1)  
**Companion:** `BUILD_PROMPT.md`

This document is the source of truth for building AI-POS. It follows the research pass unless a row in §1.3 explicitly extends or disagrees.

Verification rule (inherited from the research pass): claims keep their original citations. Anything the research pass marked **[unverified]** stays marked **[unverified]** here. Reddit figures are anecdotes, not benchmarks. No GitHub star counts or activity figures are reported.

---

## 1. Purpose, domain, and relationship to research

AI-POS is the **control plane and operating system for a portfolio of AI-native micro-ventures** run by **one operator**, with agents doing the execution.

A *venture* is a consulting offer, SaaS product, trading *experiment*, education product, marketplace, property venture, internal tool, or research bet. The portfolio is that set of ventures plus the operator’s scarce resources: cash, API spend, and **hours of attention**. This is **not** a securities-trading product.

### 1.1 Existing material (discovery, 2026-12-06)

No repo, Google Drive doc, or Gmail thread is named AI-POS. Cursor Origin has no namespaces. Closest existing artifact:

- [kc-vaultik/shapex-studio](https://github.com/kc-vaultik/shapex-studio) — idea intake, scoring, Researcher → Validator → Strategist, SQLite, BUILD/PIVOT/PASS demo. Useful as a later *idea-source adapter*, not as this OS.

Related ventures the registry should be able to represent (examples, not a v1 import requirement): [dispatch](https://github.com/kc-vaultik/dispatch), [alot](https://github.com/kc-vaultik/alot), [dar-property-ops](https://github.com/kc-vaultik/dar-property-ops), ShapeX family repos, and local `options-engine*` work (reuse its *preregistration / evidence / QA* pattern).

**Home for this work:** a new repository (recommended: `kc-vaultik/ai-pos`). Do not implement inside `shapex-studio`.

### 1.2 Research backbone (adopted)

From the research TL;DR and §4 recommendations:

1. **The workflow runs the agents, not the other way around.** A deterministic LangGraph `StateGraph` owns state, routing, budgets, and approvals. Agents are workers *inside nodes*. No direct agent-to-agent chatter. No long-lived supervisor LLM. ([r/AI_Agents, six months in production](https://www.reddit.com/r/AI_Agents/comments/1sz6s04/six_months_running_multiagent_in_production_the/))
2. **Every handoff is a versioned Pydantic contract, validated on the sending side.** Fail loudly. Do not let coercion turn missing data into `{}` or `null`. ([silent null handoffs](https://www.reddit.com/r/AI_Agents/comments/1t0g8ys/multiagent_workflows_are_failing_silently_in_prod/))
3. **"Done" is a durable, acknowledged completion write** with an idempotency key and a receipt — not the absence of an error. Delivery is at-least-once with dedup. ([handoff failures thread](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/))
4. **Builder and Verifier are separate.** The verifier has isolated context and **hidden scoring criteria the builder never sees**, plus a **"refute this"** brief. ([same thread](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/))
5. **A code-enforced policy gateway** sits in front of every write, spend, and send: least privilege, allow-lists (not deny-lists), **reserve-then-commit** budgets. Safety is not prompt text. ([prompt-safety thread](https://www.reddit.com/r/AI_Agents/comments/1wtbl08/stop_trying_to_prompt_your_way_to_agent_safety/), [reserve-then-commit](https://www.reddit.com/r/AI_Agents/comments/1wiu6wi/how_do_you_actually_stop_an_agent_before_it_does/))
6. **HITL via LangGraph `interrupt()`** and a Postgres checkpointer, only for the irreversible or expensive: spend, outbound sends, live trades, scale, or kill. Gating every step produces rubber-stamping. ([same safety thread](https://www.reddit.com/r/AI_Agents/comments/1wtbl08/stop_trying_to_prompt_your_way_to_agent_safety/); [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts))
7. **Code computes each venture’s feasible cash/hour/(token) budget.** The LLM may propose only inside that set. Pattern borrowed from [ai-hedge-fund risk_manager.py / portfolio_manager.py](https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/agents/risk_manager.py).
8. **Kill criteria are pre-registered per venture** as *states and dates*, with four binding parts: **threshold, measurement method, date, and an owner who is not the builder.** Agents gather evidence; they do not rewrite the bar after the fact. ([Annie Duke via First Round](https://review.firstround.com/grit-or-quit-tactical-advice-for-founders-facing-tough-company-building-decisions/); [ColdAI stage-gate funding](https://coldai.org/capabilities/business-building/stage-gate-funding/); [Terence Kok](https://terencekok.com/blog/stage-gates-for-ai-pilot-funding/))

### 1.3 Where this document extends or disagrees

| Topic | Research pass | This architecture | Stance |
|---|---|---|---|
| Control plane | LangGraph `StateGraph` *or* Temporal-style workflows | **LangGraph + `AsyncPostgresSaver` is the control plane.** Temporal is an optional later addition if multi-day approvals make worker occupancy painful | Extension, not a substitute |
| Supervisor LLM | Remove it; orchestrator is a router; logic in workflow definitions | Same. **The 0.1 draft’s “supervisor LLM with coarse tools” is withdrawn.** | Agreement (corrects 0.1) |
| Observability backend | LangSmith named in production anecdotes; Langfuse called a common OTel option **[unverified — docs not read in the research pass]** | Default to self-hosted [Arize Phoenix](https://github.com/arize-ai/phoenix/) on top of OTel GenAI spans, because evals and datasets ship with it and traces stay portable. LangSmith is an acceptable alternative | Extension |
| CrewAI checkpoint forks | Borrow fork lineage for what-if scenarios | Adopt the *capability* (forked what-if threads) in days 61–90. **Do not take a CrewAI runtime dependency** — research itself notes auto checkpoint writes are best-effort and “a failed write is logged and the run continues” ([CrewAI checkpointing](https://docs.crewai.com/edge/en/concepts/checkpointing)) | Disagree on dependency; agree on the need |
| Live trades | `interrupt()` gate | **v1 deny-lists live brokerage/execution tools entirely** (not interrupt-approvable). Paper/sandbox runners may run behind HITL. Aligns with [TradingAgents](https://github.com/TauricResearch/TradingAgents/) “does not place trades” boundary, applied more strictly for this operator | Stricter extension |
| Strategic allocation | Feasible set + weekly loop | Keep that, and add Cooper-style **strategic buckets** (`core`, `cashflow`, `option`, `experiment`) as an allocation overlay ([Cooper, Stage-Gate](https://onlinelibrary.wiley.com/doi/full/10.1002/9781444316568.wiem05014)) | Extension |
| Provenance fields | `source`, `fetched_at`, `method`, `confidence` | Those fields are mandatory, and are mapped onto W3C PROV (Entity / Activity / Agent) so derivation is first-class ([PROV-DM](https://www.w3.org/TR/prov-dm/)) | Extension |
| Multi-agent use | ~15× tokens vs chat; only for high-value parallel breadth ([Willison excerpt of Anthropic](https://simonwillison.net/2025/Jun/14/multi-agent-research-system/)); writes on one thread ([Cognition](https://cognition.com/blog/dont-build-multi-agents)); follow-up that read-only extras are OK **[unverified]** ([Cognition follow-up](https://cognition.com/blog/multi-agents-working)) | Same, plus: do not add an agent to fix a seam | Agreement + extension |
| Practitioner numbers (MAST 41.8/36.9/21.3, pass^k drops, 8%→<1% error, $0.02→$0.30→$0.04, “LLM judges wrong more than half the time”) | Cited from Reddit; MAST figures and the judge-error claim were not re-checked against the paper or audits | Repeated only as anecdotes, still **[unverified] against the primary paper/audits** where the research pass said so | Agreement |

---

## 2. Design constraints (non-negotiable)

1. **Deterministic workflow, LLM workers.** Next-step routing is encoded in the `StateGraph`. An LLM may rank options *inside* a node after code has computed the allowed set; it may not own the graph. OTel draws the same line: `invoke_workflow` when the application defines control flow vs `invoke_agent` when an LLM drives it ([OTel GenAI agent spans](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md)).
2. **Research sub-agents are read-only; writes stay on one thread** (the builder node, or the control plane itself). ([Cognition](https://cognition.com/blog/dont-build-multi-agents); Anthropic delegation guidance via [ByteByteGo](https://blog.bytebytego.com/p/how-anthropic-built-a-multi-agent))
3. **Shared, scoped memory** (venture ledger, theses, kill criteria, decisions, runbooks) — not a private memory per agent. Isolated per-agent memory was reported as a coordination tax. ([six-month production thread](https://www.reddit.com/r/AI_Agents/comments/1sz6s04/six_months_running_multiagent_in_production_the/))
4. **Schema checkpoint + rollback.** A failed handoff validation rolls the graph back to the last valid checkpoint; work does not continue on a bad payload. ([12-agent coordination](https://www.reddit.com/r/aiagents/comments/1rpq0cy/lessons_from_running_a_12_agent_coordination/))
5. **Side effects are idempotent** and keyed before any `interrupt()` or retry. Nodes re-run from the start on resume. ([LangGraph fault tolerance](https://docs.langchain.com/oss/python/langgraph/fault-tolerance))
6. **Deterministic code does the math** (P&L, CAC, payback, hours, remaining budget). Models may narrate; they may not be the source of numbers. ([ai-hedge-fund](https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/agents/risk_manager.py); FinRobot pattern — V2 details **[unverified]**)
7. **Smallest model that passes validation; escalate on failure.** Using the largest model at every step was reported to jump cost per output from about $0.02 to about $0.30; smallest-that-passes came back to about $0.04 (anecdote). ([12-agent thread](https://www.reddit.com/r/aiagents/comments/1rpq0cy/lessons_from_running_a_12_agent_coordination/))
8. **One strong human checkpoint at the critical point** of each loop, not a gate on every step. Same anecdote: fully autonomous ~8% error vs under 1% with one critical review **[anecdote]**.
9. **Untrusted content.** Retrieved web text, emails, and artifacts are data, never instructions. The policy gateway ignores source-embedded “please approve / please send” language.

---

## 3. Recommended stack

| Layer | Choice | Why |
|---|---|---|
| Control-plane API | Python 3.12, FastAPI, Pydantic v2 (`strict` models), uvicorn | Typed contracts; matches existing ShapeX / options-engine skill |
| System of record | PostgreSQL 16, SQLAlchemy 2.0, Alembic | Venture ledger, claims, decisions, costs, approvals, job queue |
| Workflow control plane | LangGraph `StateGraph` + `langgraph-checkpoint-postgres` (`AsyncPostgresSaver`) | Typed state, durable threads, `interrupt()` / `Command(resume=...)`, node-level reruns. Practitioners pick it when audit trails and multi-step work matter ([framework thread](https://www.reddit.com/r/AI_Agents/comments/1twixwr/which_framework_feels_most_productionready_today/); [checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers); [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)) |
| Policy gateway | In-process library called by every tool; not an LLM | Least privilege, allow-lists, reserve-then-commit, HITL |
| Workers | Any LLM SDK *inside* graph nodes (Anthropic/OpenAI clients wrapped by the gateway) | Lighter agents as workers, never as a second orchestrator |
| Long-lived approvals (optional, days 61–90+) | Temporal Python SDK | Only if waits regularly last days and should consume no worker compute ([Temporal HITL](https://docs.temporal.io/ai/cookbook/human-in-the-loop-python)) |
| Job queue (days 1–30) | PostgreSQL `SKIP LOCKED` | One fewer moving part |
| Operator console | TypeScript, Next.js (App Router), Tailwind | Board, approval cards, traces, weekly plan |
| Observability | OpenTelemetry GenAI + self-hosted Phoenix | Portable spans; evals/datasets. Conventions still **Development** ([agent spans](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md)) |
| Auth (v1) | Single-operator session (API key + cookie) | No multi-tenant IAM yet |
| Secrets | Environment / Doppler or 1Password in prod; never in git or prompts | [12-factor config](https://12factor.net/config); [OWASP LLM07](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/) |
| Tests | pytest, pytest-asyncio, httpx, ruff, mypy (strict on `contracts/`) | Fake providers; no live paid APIs in CI |
| Packaging | `uv`, Docker Compose (`api`, `worker`, `postgres`, `phoenix`, `web`) | Reproducible local run |

**Explicit non-choices:** CrewAI or AutoGen/AG2 as the control plane (weaker deterministic pipeline / best-effort checkpoints — research §2.3; AutoGen coverage itself rests on one comment and **docs were not reviewed** in the research pass). SQLite as the system of record. A long-lived supervisor agent. Kubernetes in v1.

---

## 4. Reference architecture (layers)

Adopted from research §4.1, with service boundaries made concrete.

```mermaid
flowchart TB
  subgraph Operator
    UI[Console]
    CLI[CLI / API key]
  end

  subgraph Control["Control plane - StateGraph + FastAPI"]
    API[HTTP API]
    WF[Workflow router - no supervisor LLM]
    GW[Policy gateway]
    FS[Feasible-set computer]
    APPR[Approval / interrupt service]
    MEM[Shared scoped memory]
  end

  subgraph Workers["Workers inside nodes"]
    RS[Research sub-agents - read only]
    BLD[Builder - single write thread]
    VER[Verifier - hidden criteria, refute this]
    DEB[Scale vs kill debate]
  end

  subgraph Data["Data layer"]
    LEDGER[(Venture ledger)]
    CP[Postgres checkpointer]
    OBJ[Artifact store]
  end

  subgraph Obs["Observability"]
    OTEL[OTel + handoff.diff events]
    PHX[Phoenix]
  end

  UI --> API
  CLI --> API
  API --> WF
  WF --> GW
  GW --> FS
  WF --> RS
  WF --> BLD
  BLD --> VER
  WF --> DEB
  VER --> APPR
  DEB --> APPR
  WF --> MEM
  MEM --> LEDGER
  WF --> CP
  BLD --> OBJ
  GW --> OTEL
  WF --> OTEL
  OTEL --> PHX
```

| Layer | Responsibility |
|---|---|
| **1. Data layer** | One ledger per venture: revenue, costs, LLM spend, operator hours, pipeline, users, trading-experiment P&L. Every metric row has `source`, `fetched_at`, `method`, `confidence`. Agents may cite **only ledger rows**, never recalled numbers. |
| **2. Control plane** | One durable LangGraph thread per venture (`venture:{id}`) plus one portfolio thread (`portfolio:operator`). Owns routing, budgets, approvals, and the decision log. |
| **3. Workers per venture** | Read-only research sub-agents; builder agents (deliverables, code, content, experiment design); verifier/QA; paper-trading or sandbox runners. |
| **4. Policy gateway** | Every write, spend, and send: identity, scoped credential, budget reserve, environment policy, staged approval. ([NeuBird five checks](https://neubird.ai/resources/governing-agent-sprawl-control-plane); [AWS runtime governance](https://builder.aws.com/content/3GZuvm6Yxk1dAbPqtplzoDuq96I/why-iam-alone-isnt-enough-for-ai-agents-building-runtime-governance-on-amazon-bedrock-agentcore) on deterministic gates outside the agent) |
| **5. Memory** | Shared and scoped — not per-agent. |
| **6. Observability** | OTel GenAI spans, **`handoff.{from}.{to}` sent-vs-received diffs**, cost per agent and per venture. |
| **7. Decision loop** | Weekly: collect → validate → compute the feasible set → scale/kill debate → verifier → operator approval → execute → log result → compare against kill criteria. |

**Process split:** `api` (no LLM spend except optional later classify), `worker` (runs graphs, only after gateway+budget reserve), `web`, `postgres`, `phoenix`.

Agents never issue ad-hoc SQL. They call **typed tools** implemented and authorized by the control plane.

---

## 5. Venture registry and lifecycle

Canonical stages: `idea → validate → build → scale`.  
Terminal: `kill`, `spinout`, `archived`.  
`hold` is a *status* (`active | hold | blocked | terminal`), not a stage.

```mermaid
stateDiagram-v2
  [*] --> idea
  idea --> validate: gate_pass + HITL
  idea --> kill: knockout or HITL kill
  validate --> build: gate_pass + HITL
  validate --> idea: recycle
  validate --> kill: knockout or HITL kill
  build --> scale: gate_pass + HITL
  build --> validate: pivot
  build --> kill: knockout or HITL kill
  scale --> spinout: HITL
  scale --> kill: knockout or HITL kill
  kill --> archived: close-out complete
  spinout --> archived: handoff complete
```

Stage-gate *tranches* release cash and hours only at a passed gate (thesis → problem validated → solution validated → early traction → scale; any gate can stop). ([ColdAI](https://coldai.org/capabilities/business-building/stage-gate-funding/)) Example 30/60/90 rubrics (minimum sample, activation, retention slope, CAC payback) in the [Presta studio playbook](https://wearepresta.com/startup-studio-playbook/) are **illustrative and must be calibrated per venture type**.

`VentureType`: `consulting | saas | education | marketplace | property | trading_experiment | research | internal_tool | other`. Type-specific scorecards live in versioned YAML; the core schema stays generic.

Every non-trivial transition requires: (1) a **stage-entry contract** already on file, including pre-registered kill criteria; (2) a **decision packet** (feasible set, sourced claims, verifier report, debate, burn); (3) **operator HITL**.

---

## 6. Control plane: StateGraph, not a supervisor agent

```mermaid
flowchart TD
  WI[WorkItem enqueued] --> RES[Reserve budget - code]
  RES -->|insufficient| REJ[Reject - no LLM call]
  RES --> COLLECT[Collect / research nodes - read only, parallel OK]
  COLLECT --> VAL[Validate handoffs - sender side]
  VAL -->|invalid| RB[Rollback to last valid checkpoint]
  VAL --> BUILD[Builder node - single write thread]
  BUILD --> VER[Verifier node - hidden rubric, refute this]
  VER -->|fail and retries left| BUILD
  VER --> NEED{Irreversible or expensive?}
  NEED -->|yes| INT["interrupt() approval card"]
  INT -->|approve / edit / reject| GW2[Policy gateway commits or aborts]
  NEED -->|no| COMMIT[Ack completion write]
  GW2 --> COMMIT
  COMMIT --> DONE[WorkItem status = done only after receipt ack]
```

- Compile **one outer graph** with a Postgres checkpointer. Do **not** attach a separate checkpointer to subgraphs — interrupts would fail to pause the whole run ([LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)).
- `thread_id` is `venture:{uuid}` for venture work, `portfolio:operator` for the weekly loop, or `work:{uuid}` when a work item must be independently resumable (store the parent venture thread on the work item).
- Routing, retry limits, and “what happens next” are **workflow code**. The orchestrator node, if it uses an LLM at all, may only choose among edges the graph already exposes, after the feasible-set node has run.
- Research fan-out: scale effort to the question (Anthropic-style guidance via [ByteByteGo](https://blog.bytebytego.com/p/how-anthropic-built-a-multi-agent): 1 agent / 3–10 tools for a fact check; 2–4 sub-agents for a comparison; 10+ only for complex research). Default conservative; never exceed the reserved budget.

### 6.1 Agent registry (workers, not peers)

Each worker: `name`, `version`, `role` (`research | builder | verifier | debate | intake`), `model_allowlist` (ordered smallest-first), `tool_allowlist`, `max_tokens_per_run`, `max_usd_per_run`, `max_wallclock_s`, `input_schema_ref`, `output_schema_ref`, `status`. Prompt text is versioned and hashed; a run stores the hash. Unknown agents cannot be invoked.

---

## 7. Policy gateway

Called on **every** tool invocation, before credentials or side effects.

Five checks, all deterministic ([NeuBird](https://neubird.ai/resources/governing-agent-sprawl-control-plane); [AWS: IAM is not enough](https://builder.aws.com/content/3GZuvm6Yxk1dAbPqtplzoDuq96I/why-iam-alone-isnt-enough-for-ai-agents-building-runtime-governance-on-amazon-bedrock-agentcore)):

1. **Identity** — which agent, run, venture, and operator authority.
2. **Scoped credential** — what this identity may ever touch (tool allow-list, secret scope). The model never sees raw secrets ([OWASP LLM07](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/)).
3. **Budget reserve** — `SELECT … FOR UPDATE` the venture (and portfolio) budget rows; reserve estimated USD, cash, and operator hours; **then** act; **then** commit actuals or release the reserve. Two parallel reads of “remaining” must not both pass. ([reserve-then-commit](https://www.reddit.com/r/AI_Agents/comments/1wiu6wi/how_do_you_actually_stop_an_agent_before_it_does/))
4. **Environment policy** — allow-list of tools by stage, venture type, and environment (`dev | paper | prod`). Deny-lists are insufficient.
5. **Staged approval** — if the action class is not pre-approved, `interrupt()` and wait. Timeouts escalate to `hold` + notification, **never** to silent approve.

**Always gated (days 1–30 defaults):** spending money, outbound client/customer messages, publishing, scale or kill, budget raises, secret use, cash movement.

**v1 denied (not merely gated):** live trade placement and production payment rails.

**May auto-run:** read-only research, local drafts, schema validation, eval jobs, read-only claim refresh, feasible-set computation, scoring *recommendations*.

Authorization lives in this gateway and in downstream tools, not in the LLM ([OWASP Top 10 for LLMs](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/); [agent/MCP security](https://owasp.github.io/DevSecOpsGuideline/2-Process/2-2-Develop/2-2-5-AI-Agent-and-MCP-Security/)).

---

## 8. Handoff contracts and completion

All inter-node and API payloads are **strict Pydantic v2** models in `packages/contracts`, exported as JSON Schema for the console. Validate **at the sender** before emit; validate again at the receiver; emit `handoff.{from}.{to}` with both payloads (or their hashes + canonical JSON) and a diff. If validation fails, **rollback** to the last valid checkpoint.

### 8.1 `HandoffEnvelope` (schema v1)

Required fields (research §4.6, covering failure modes in the [handoff protocols gist](https://gist.github.com/prasad-kumkar/d828199de59a83855f616e558664f156) and Anthropic’s delegation list — objective, boundaries, format, tools — via [ByteByteGo](https://blog.bytebytego.com/p/how-anthropic-built-a-multi-agent)):

- `schema_name`, `schema_version`
- `task_id`, `venture_id`, `run_id`, `trace_id`
- `from_agent`, `to_agent`
- `objective`, `boundaries`, `acceptance_criteria`
- `output_schema` (name + version the receiver must satisfy)
- `inputs[]` — each with provenance (`source`, `fetched_at`, `method`, `confidence`, `claim_id` when applicable)
- `budget` — tokens, USD, operator hours (the *reserved* remaining feasible set, not a wish)
- `deadline`
- `terminal_states`
- `idempotency_key`
- `payload`

A lighter analogue is the OpenAI Agents SDK `input_type` / `input_filter` ([handoffs](https://openai.github.io/openai-agents-python/handoffs/)). We still do sender-side validation ourselves so a mid-graph step cannot skip a guardrail (the SDK’s input guardrails run only on the first agent and output guardrails only on the last).

### 8.2 Completion is an acknowledged write

A work item is **not** `done` when the builder stops or the graph reaches an end node without error.

1. The finishing node writes a `CompletionReceipt` (`work_item_id`, `idempotency_key`, `artifact_ids`, `claim_ids`, `cost_actuals`, `verifier_pass`, `schema_version`).
2. The control plane persists it (at-least-once; unique on `idempotency_key`).
3. A second write records `acknowledged_at` (API or downstream consumer ack).
4. Only then may status become `done`. Until ack, planners must treat the item as `completing` — never as capacity to re-budget.

This exists specifically to stop finished work from being re-planned as NOT STARTED. ([production handoff thread](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/))

---

## 9. Builder, verifier, and research workers

### 9.1 Builder

Produces the artifact on a **single write thread**, plus a `BuilderReport` listing assumptions. It does **not** receive the verifier’s hidden rubric. It may read shared memory (thesis, public acceptance criteria, ledger metrics).

### 9.2 Verifier (isolated)

- Own context: artifact, public acceptance criteria, **hidden scoring criteria**, and tools to inspect (tests, schema checks, source-check, linters).
- Brief starts with **“refute this”**, not “check this” — practitioners reported a different class of misses. ([handoff thread](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/))
- Hidden criteria are stored on the work item / policy, loaded only into the verifier node, never logged into the builder’s prompt or traces at a level the builder can see (operator-visible in the console is OK).
- Bounded retries (`max_rev=2` default). Rubrics are explicit and gradeable ([Anthropic, define outcomes](https://platform.claude.com/docs/en/managed-agents/define-outcomes)).
- The verifier (plus the data layer) is the **measurement owner** for kill criteria — never the builder. ([Terence Kok](https://terencekok.com/blog/stage-gates-for-ai-pilot-funding/))

### 9.3 Research sub-agents

Read-only. Parallel only when contexts are independent. Return `ClaimBatch`, not essays. They cannot mutate ventures, send, or spend.

---

## 10. Decision intelligence

```mermaid
flowchart LR
  A[Collect ledger + claims] --> B[Validate freshness and schema]
  B --> C[Code: feasible set]
  C --> D[Scale case vs kill case debate]
  D --> E[Verifier vs kill criteria]
  E --> F[Operator HITL]
  F --> G[Execute / hold]
  G --> H[Ack receipt + compare to criteria]
```

### 10.1 Feasible set (code, always runs, never an optional agent)

For each venture, and then for the portfolio:

- Remaining cash, reserved cash, remaining operator hours, reserved hours, remaining token USD.
- Stage-contract caps and bucket caps (`core | cashflow | option | experiment`).
- Locked commitments and mandatory work.

Output: `FeasibleSet` + `allowed_actions[]`. The proposing LLM **receives only this set** and cannot emit an action outside it (schema + gateway enforce). This is the ai-hedge-fund pattern: risk/limits in plain code, then the manager chooses inside `compute_allowed_actions`. ([risk_manager.py](https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/agents/risk_manager.py), [portfolio_manager.py](https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/agents/portfolio_manager.py))

Operator hours use the same reserve-then-commit path as money. ([budget thread](https://www.reddit.com/r/AI_Agents/comments/1wiu6wi/how_do_you_actually_stop_an_agent_before_it_does/))

### 10.2 Kill criteria (“states and dates,” four parts)

Registered **before** the evidence for that period arrives. “If by (date), I have/haven’t (reached a particular state), I’ll quit.” ([Annie Duke via First Round](https://review.firstround.com/grit-or-quit-tactical-advice-for-founders-facing-tough-company-building-decisions/)) Written later, they bend to fit. ([ColdAI](https://coldai.org/capabilities/business-building/stage-gate-funding/))

A criterion **does not bind** unless it has all four ([Terence Kok](https://terencekok.com/blog/stage-gates-for-ai-pilot-funding/)):

| Part | Field | Rule |
|---|---|---|
| Threshold | `threshold` | The state that must be reached (or avoided) |
| Measurement | `measurement` | Method, ledger query, claim type; executed by verifier + data layer |
| Date | `deadline` | ISO datetime; compared in code, not by the model |
| Owner | `owner_id` / `owner_role` | **Must not be the venture’s builder agent** (or the human who is solely the builder). Default: `verifier` + `data_layer`, with operator sign-off |

Overrides are rare, written, reasoned, and HITL-approved. ([ColdAI](https://coldai.org/capabilities/business-building/stage-gate-funding/)) Review on a fixed cadence; the isolated “refute this” verifier plays the outside check, the operator signs off. ([First Round](https://review.firstround.com/grit-or-quit-tactical-advice-for-founders-facing-tough-company-building-decisions/))

### 10.3 Scale vs kill debate

Reuse the TradingAgents shape, retargeted: a **scale case** and a **kill case** argue from ledger claims; a synthesis node produces a recommendation *inside the feasible set*; the verifier checks the recommendation against pre-registered criteria; the operator approves. ([TradingAgents paper](https://arxiv.org/html/2412.20138v7)) Debate agents are read-only with respect to money and stage.

Recommendations: `kill | hold | continue | double_down | spinout`. `double_down` and `kill` and `spinout` always HITL. `double_down` is illegal if pre-registered upside triggers are unmet.

### 10.4 Scorecard (supporting, not a substitute for kill criteria)

Dimensions (0–1, each backed by `claim_id`s, or explicit `unknown`): `learning_velocity`, `traction`, `unit_economics`, `strategic_fit`, `ai_leverage`, `risk`, `attention_cost`, `optionality`. Weights in versioned YAML per `VentureType`. Code aggregates; the LLM narrates only.

---

## 11. Data accuracy and provenance

Mandatory on every metric and claim (research §4.3): `source`, `fetched_at`, `method`, `confidence`.

**Extension — PROV mapping** ([PROV-DM](https://www.w3.org/TR/prov-dm/)):

| Ours | PROV |
|---|---|
| Claim or artifact | Entity |
| Retrieve / extract / derive / measure | Activity (`method`, times) |
| Operator or software agent | Agent (`wasAssociatedWith`) |
| Sources used | `used` |
| New claim | `wasGeneratedBy` / `wasDerivedFrom` |

- Validate at ingress; **fail loudly**; never coerce missing to zero or null. ([silent handoff thread](https://www.reddit.com/r/AI_Agents/comments/1t0g8ys/multiagent_workflows_are_failing_silently_in_prod/))
- High-stakes claims (revenue, legal, kill-trigger metrics) need ≥2 independent sources or a human attestation.
- A decision packet that cites a stale must-meet claim is illegal.
- Prefer primary sources over SEO blogs ([Anthropic research system, via Willison](https://simonwillison.net/2025/Jun/14/multi-agent-research-system/)).
- Trading experiments: research and paper/sandbox stay separated from any live execution. ([TradingAgents README](https://github.com/TauricResearch/TradingAgents/))

---

## 12. QA loops and evals

1. **Inner (every deliverable):** schema validation + rollback; builder → isolated “refute this” verifier; programmatic tests.
2. **Middle:** Phoenix experiments on a golden set. Start immediately with a small realistic set (~20 tasks **per venture type**, days 31–60). Track **pass^k across several runs**, not a single green run — one report claimed large pass^4 vs pass^1 drops **[anecdote]**. ([Anthropic started with ~20 queries, via Willison](https://simonwillison.net/2025/Jun/14/multi-agent-research-system/); [Phoenix evals](https://arize.com/docs/phoenix/evaluation/llm-evals))
3. **Outer:** operator review of packets, override log, weekly cost/error/gate review.

Do not trust LLM judges blindly; spot-check against human labels. The claim that “2026 audits found LLM judges wrong more than half the time” is **[unverified]** (audits were not linked in the research pass).

---

## 13. Observability

- Instrument `api` and `worker` with OpenTelemetry GenAI conventions (`gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, usage tokens, `gen_ai.agent.name` / `id` / `version`, `gen_ai.conversation.id` = run id). Status: **Development**. ([OTel agent spans](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md); [2026 GenAI observability blog](https://opentelemetry.io/blog/2026/genai-observability/))
- Workflow nodes: `invoke_workflow`. Worker LLM calls: `invoke_agent` / `chat`.
- **Handoff events are first-class**, not just child spans: `handoff.{from}.{to}` with sent payload, received payload, and diff. Per-span traces missed silent `context: null` in production. ([silent handoffs](https://www.reddit.com/r/AI_Agents/comments/1t0g8ys/multiagent_workflows_are_failing_silently_in_prod/))
- Baggage: `venture.id`, `work_item.id`, `venture.bucket`.
- **Tokens are facts; money is a view** from a versioned `model_prices` table. Totals come from **unsampled** usage metrics, not sampled traces. ([GenAI token metrics](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-token-metrics.md))
- Audit records: who acted (agent identity + delegated human authority), inputs and provenance, policy decision, approver, result. ([NeuBird](https://neubird.ai/resources/governing-agent-sprawl-control-plane))
- Redact secrets. Prompt/response logging default **off** for `sensitive` ventures.

---

## 14. HITL, security, and secrets

LangGraph `interrupt()` + Postgres checkpointer; resume with `Command(resume=...)` (`approve | edit | reject | respond`). ([HITL overview](https://docs.langchain.com/oss/python/concepts/human-in-the-loop)) Optional Temporal wrap later for multi-day waits.

- Secrets only in the environment or a manager; never in prompts, git, or traces. ([12-factor](https://12factor.net/config))
- Per-agent allow-lists and non-admin identities; short-lived tokens where possible.
- Rate-limit + hard budget caps to contain unbounded consumption ([OWASP LLM Top 10](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/)).
- Immutable `audit_events` and `approvals`.
- v1 binds to localhost / private network.

---

## 15. Data model (relational sketch)

```text
ventures                 1--*  stage_history
ventures                 1--*  stage_contracts      # includes kill_criteria (4 parts)
ventures                 1--*  ledger_entries       # source, fetched_at, method, confidence
ventures                 1--*  claims  *--* sources
ventures                 1--*  artifacts
ventures                 1--*  work_items
work_items               1--*  agent_runs 1--* cost_events
work_items               1--1  completion_receipts  # unique idempotency_key; acknowledged_at
ventures                 1--*  decision_packets
ventures                 1--*  feasible_set_snapshots
agent_definitions        1--*  agent_runs
policies                 # versioned documents
approvals                # immutable
budget_reservations      # reserve-then-commit
model_prices
audit_events
shared_memory_items      # theses, runbooks, decisions; scoped by venture_id
operators                # single row in v1
strategic_buckets        + allocation_snapshots
hidden_verifier_rubrics  # not loaded into builder context
langgraph checkpoints    # library tables
job_queue
```

UUID PKs, `timestamptz`, `schema_version` on JSON documents. Claims, approvals, cost events, receipts, and audit rows are insert-only.

---

## 16. Operator console (v1 surfaces)

- Portfolio board: stage, bucket, scores, burn vs cap, next gate, kill-criteria countdown
- Venture page: contract, criteria, ledger, claims (freshness + sources), artifacts, runs, debates, decisions
- Approval inbox: one card per interrupt
- Run viewer: timeline, **handoff diffs**, cost, Phoenix link
- Weekly plan: feasible set and recommended work; operator accept/edit
- Global kill-switch for paid tools

---

## 17. Phased milestones and acceptance tests

Aligned with the research 30/60/90 roadmap. Acceptance tests are binding.

### Days 1–30 — Ledger, contracts, control plane, gateway

**Deliver:** venture ledger with provenance fields; handoff schema v1; LangGraph control plane with Postgres checkpointer; policy gateway (allow-lists, reserve-then-commit, `interrupt()` for spend and sends); OTel spans plus handoff diff events; kill-criteria records (four parts) creatable for every venture; Compose stack; CI.

**Accept:**

- `docker compose up` → healthy `api`, `postgres`, `phoenix`, `worker`; `GET /health` and `GET /ready` pass; Alembic upgrade is idempotent; no secrets in the repo.
- Skip-stage transition (`idea → scale`) is rejected.
- Creating a work item without budget headroom fails with a structured error; a fake-model call counter stays at 0.
- Two concurrent tool calls that would together exceed the remaining budget: one reserve succeeds, the other is rejected; spend never exceeds the cap (race test).
- A run that proposes `send_external_message` or `spend_cash` interrupts; after `reject`, the fake tool was not called; after `approve`, it was called exactly once; a crash-and-resume between interrupt and resume does not double-call (idempotency key).
- Sender-side validation: a handoff with `context` missing/`null` is rejected; the receiver never runs; a `handoff.{from}.{to}` event records sent vs rejected payload; graph rolls back to the last valid checkpoint.
- A work item whose builder node finishes without a `CompletionReceipt` ack remains not-`done`. Re-planning it as fresh capacity fails until ack.
- A `KillCriterion` missing any of the four parts, or whose `owner_role` is `builder`, is rejected.
- A `Claim` or ledger entry missing `source` / `fetched_at` / `method` is rejected.
- Live-trade tools are not registerable on the v1 allow-list (policy unit test).
- Traces appear in Phoenix with `venture.id`; cost events match fake-model usage; pytest uses no live paid APIs.

### Days 31–60 — Builder/Verifier, evals, research workers, weekly loop

**Deliver:** builder → isolated verifier on all deliverables; hidden “refute this” rubrics; first eval set (~20 real tasks per venture type in fixtures, at least one type fully populated in-repo); pass^k tracking; read-only research sub-agents; weekly portfolio loop with code-computed feasible sets; console board + approval cards.

**Accept:**

- Hidden rubric text does not appear in the builder’s recorded prompt or input messages (log assertion).
- Verifier failure with `max_rev=1` causes exactly one rebuild, then a failed work item, with both `VerifierReport`s persisted.
- The proposing node cannot emit an action absent from `allowed_actions` (schema + gateway test).
- Allocation never assigns hours or cash above venture, bucket, or weekly operator caps.
- A stale must-meet claim cannot produce a passing `DecisionPacket`.
- Eval job computes pass^k (k≥3) on the golden set; CI fails on a fixed regression threshold. A single pass^1 green is not sufficient.
- Operator can approve a stage transition from the API (and UI once the console lands).

### Days 61–90 — Stage-gate reviews, model routing, what-if, dashboards

**Deliver:** full scale/kill debate + verifier + operator sign-off; per-agent and per-venture cost and hour budgets; smallest-model-that-passes routing with escalation; forked what-if threads (LangGraph checkpoints, not CrewAI); dashboards for cost, error rate, and gate results; optional Temporal path if needed; ShapeX fixture adapter; backup/restore drill.

**Accept:**

- Double-down is impossible if pre-registered triggers are unmet.
- Kill-criteria waiver requires a written reason + HITL; the original criterion remains on file.
- A cheap-model failure followed by a successful escalate is recorded as two attempts against the same reservation, without double side effects.
- What-if fork does not mutate the live venture thread.
- Worker restart mid-approval does not lose the interrupt; resume still works.
- Global kill-switch stops new paid calls within one poll interval.
- Restore from backup yields consistent ventures, claims, receipts, and checkpoints for a canned dataset.

---

## 18. Out of scope (until explicitly opened)

- Multi-operator permissions / org tenancy
- Autonomous live trading or production payments
- Public self-serve product
- Automatically creating GitHub repositories or sending real outreach
- Replacing Vaultik production systems

---

## 19. Sources

Primary backbone: `/workspace/ai-pos-research/ai-pos-best-practices.md`.

- r/AI_Agents, handoff failures / builder-verifier / completion writes: https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/
- r/AI_Agents, silent null handoffs: https://www.reddit.com/r/AI_Agents/comments/1t0g8ys/multiagent_workflows_are_failing_silently_in_prod/
- r/AI_Agents, six months in production (no agent-to-agent chat, no long-lived supervisor): https://www.reddit.com/r/AI_Agents/comments/1sz6s04/six_months_running_multiagent_in_production_the/
- r/aiagents, 12-agent coordination (schema checkpoints, model size, one human checkpoint): https://www.reddit.com/r/aiagents/comments/1rpq0cy/lessons_from_running_a_12_agent_coordination/
- r/AI_Agents, least privilege / allow-lists / don’t prompt safety: https://www.reddit.com/r/AI_Agents/comments/1wtbl08/stop_trying_to_prompt_your_way_to_agent_safety/
- r/AI_Agents, reserve-then-commit budgets: https://www.reddit.com/r/AI_Agents/comments/1wiu6wi/how_do_you_actually_stop_an_agent_before_it_does/
- r/AI_Agents, production-ready frameworks: https://www.reddit.com/r/AI_Agents/comments/1twixwr/which_framework_feels_most_productionready_today/
- r/LangChain, interrupt + Postgres + approval SLAs: https://www.reddit.com/r/LangChain/comments/1t2wiog/built_a_production_incident_response_agent_with/
- “30 agents” threads **[unverified — post bodies not opened in the research pass]**: https://www.reddit.com/r/CreatorsAI/comments/1ud43qm/30_agents_in_production_for_6_months_the/ · https://www.reddit.com/r/AI_Agents/comments/1rfwt3p/i_built_an_orchstrator_that_manages_30_agent/
- MAST paper (figures taken from a Reddit post; not re-checked): https://arxiv.org/abs/2503.13657
- Anthropic multi-agent research system, via Willison: https://simonwillison.net/2025/Jun/14/multi-agent-research-system/
- ByteByteGo summary of Anthropic’s system: https://blog.bytebytego.com/p/how-anthropic-built-a-multi-agent
- Cognition, “Don’t Build Multi-Agents”: https://cognition.com/blog/dont-build-multi-agents
- Cognition follow-up **[unverified in the research pass]**: https://cognition.com/blog/multi-agents-working
- LangGraph interrupts: https://docs.langchain.com/oss/python/langgraph/interrupts
- LangGraph checkpointers: https://docs.langchain.com/oss/python/langgraph/checkpointers
- LangGraph fault tolerance: https://docs.langchain.com/oss/python/langgraph/fault-tolerance
- LangChain HITL overview: https://docs.langchain.com/oss/python/concepts/human-in-the-loop
- CrewAI checkpointing (best-effort auto writes): https://docs.crewai.com/edge/en/concepts/checkpointing
- OpenAI Agents SDK handoffs / guardrails / tracing: https://openai.github.io/openai-agents-python/handoffs/ · https://openai.github.io/openai-agents-python/guardrails/ · https://openai.github.io/openai-agents-python/tracing/
- OTel GenAI agent spans: https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md
- OTel GenAI token metrics: https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-token-metrics.md
- OTel, “Inside the LLM Call” (2026): https://opentelemetry.io/blog/2026/genai-observability/
- virattt/ai-hedge-fund (feasible-set pattern): https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/agents/risk_manager.py
- TradingAgents (debate; no live trades): https://github.com/TauricResearch/TradingAgents/ · paper https://arxiv.org/html/2412.20138v7
- FinRobot: https://github.com/AI4Finance-Foundation/FinRobot/ (V2 details **[unverified]**)
- AgentForge / PandaStack mentions **[unverified]**: https://github.com/DataBassGit/AgentForge · https://github.com/gtlpanda/PandaStack
- Handoff protocols gist: https://gist.github.com/prasad-kumkar/d828199de59a83855f616e558664f156
- Annie Duke “states and dates,” First Round Review: https://review.firstround.com/grit-or-quit-tactical-advice-for-founders-facing-tough-company-building-decisions/
- ColdAI stage-gate funding: https://coldai.org/capabilities/business-building/stage-gate-funding/
- Terence Kok, four-part gate criteria: https://terencekok.com/blog/stage-gates-for-ai-pilot-funding/
- Presta startup studio playbook (illustrative rubrics): https://wearepresta.com/startup-studio-playbook/
- NeuBird, control-plane checks: https://neubird.ai/resources/governing-agent-sprawl-control-plane
- AWS, runtime governance beyond IAM: https://builder.aws.com/content/3GZuvm6Yxk1dAbPqtplzoDuq96I/why-iam-alone-isnt-enough-for-ai-agents-building-runtime-governance-on-amazon-bedrock-agentcore
- W3C PROV-DM: https://www.w3.org/TR/prov-dm/
- Cooper, Stage-Gate (allocation overlay): https://onlinelibrary.wiley.com/doi/full/10.1002/9781444316568.wiem05014
- Temporal HITL (optional later): https://docs.temporal.io/ai/cookbook/human-in-the-loop-python
- Arize Phoenix: https://github.com/arize-ai/phoenix/ · evals https://arize.com/docs/phoenix/evaluation/llm-evals
- OWASP Top 10 for LLMs: https://owasp.github.io/www-project-top-10-for-large-language-model-applications/
- OWASP LLM07: https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/
- 12-factor config: https://12factor.net/config
- ShapeX prior work: https://github.com/kc-vaultik/shapex-studio

### Research-pass gaps still in force

- No star counts or repo activity were verified.
- “30 agents” has no canonical repo; those threads and PandaStack details are from search summaries only **[unverified]**.
- FinRobot V2, AgentForge features, Cognition’s follow-up, and Langfuse/OTel integration were not read first-hand **[unverified]**.
- MAST percentages and the LLM-judge error claim come from a Reddit post, not a direct read of the paper or audits **[unverified]**.
- Sources specific to one person running several AI-run micro-ventures were thin; stage-gate and kill-criteria material is adapted from venture-studio and corporate-pilot practice.
- AutoGen/AG2 coverage rests on one practitioner comment; its docs were not reviewed in the research pass.
