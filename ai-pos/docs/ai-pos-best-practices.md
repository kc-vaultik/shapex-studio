# AI-POS Best Practices — Research Pass 1

Prepared for Kunaal Chande · Sunday, Dec 6, 2026 (ET)

Scope: AI-POS (AI Portfolio Operating System) is a system for **one operator running a portfolio of AI-native micro-ventures** (consulting, SaaS, trading experiments, education), with agents doing the execution. It is not a financial-asset portfolio tool. The "portfolio" decisions are about where capital and operator time go across ventures, and when to scale, pivot or kill one.

Verification note: every claim below links to the page it came from. Reddit numbers are what individual posters reported about their own systems. They are anecdotes, not benchmarks. **No GitHub star counts or activity figures are given, because none were verified in this pass.** Anything that rests only on a search-engine summary, rather than page text I read, is marked **[unverified]**.

---

## TL;DR — top recommendations

1. **The workflow runs the agents, not the other way round.** Build a deterministic control plane (a LangGraph `StateGraph`, or Temporal-style workflows) that owns state, routing, budgets and approvals. Agents are workers inside its nodes. Don't let agents chat with each other directly.
2. **Every handoff follows a typed contract, checked at the sending side.** Most multi-agent failures happen at handoffs, not inside the model.
3. **Builder and Verifier are separate.** The verifier gets its own context and scoring criteria the builder never sees, and it is told to try to refute the work.
4. **Spending money, sending messages, or anything irreversible goes through an approval gate enforced in code** (least privilege, allow-lists, reserve-then-commit budgets), never through prompt text.
5. **Kill criteria are written down in advance ("states and dates") for each venture.** Agents gather the evidence, and each stage-gate review compares it against those thresholds. Agents don't get to argue the thresholds after the fact.

---

## 1. Key production lessons (r/AI_Agents, r/LangChain and similar)

| Lesson | What practitioners reported | Source |
|---|---|---|
| **Structured handoffs are where things break** | One poster says their multi-agent failures were "almost never the model — they were the handoffs." They cite the Berkeley MAST study (1,600+ annotated traces across 7 frameworks). Its failure buckets: specification/design 41.8%, inter-agent misalignment 36.9%, verification 21.3%. | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/) · paper: [arXiv:2503.13657](https://arxiv.org/abs/2503.13657) (figures taken from the post; I didn't re-check them against the paper) |
| **Silent null handoffs** | In a 4-agent pipeline, the Researcher got `context: null` from the Planner and the Writer kept going anyway. LangSmith showed each span but not the sent-vs-received diff. The fix in replies: log `handoff.{from}.{to}` as its own event, and validate at the source, because Pydantic/Zod coercion can quietly turn bad input into `{}` or `null`. | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1t0g8ys/multiagent_workflows_are_failing_silently_in_prod/) |
| **"Done" has to be a recorded, acknowledged write** | A comment describes finished work still marked NOT STARTED and approvals still "pending" weeks after they were granted. Later planners then re-budgeted work that was already done. The fix: completion is a durable write that must be confirmed. Delivery is at-least-once, with dedup on the write. | [same thread](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/) |
| **Builder + Verifier** | The most underused fix the poster names is a dedicated verifier with isolated context and scoring criteria the producers never see. A commenter adds that a "try to refute this" brief catches a different class of failure than a "check this" brief. | [same thread](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/) |
| **No long-lived agent chats or supervisor agents** | Someone running 8 agents for six months removed direct agent-to-agent chat within a month: "Conversations drift, no audit trail, no cancellation primitive." Long-running supervisor agents were replaced by workflows, which "survive restarts." The orchestrator became a router; the logic lives in workflow definitions. | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1sz6s04/six_months_running_multiagent_in_production_the/) |
| **Shared memory beats isolated per-agent memory** | The same poster found per-agent isolated memory to be "a coordination tax," with the same facts re-derived in five places. They moved to one shared memory store with scoped reads. | [same](https://www.reddit.com/r/AI_Agents/comments/1sz6s04/six_months_running_multiagent_in_production_the/) |
| **Schema checkpoints between handoffs, with rollback** | Someone running 12 agents built schema validation into every handoff and rolled back to the last valid state when a check failed. They report this added about 40% more code but "eliminated almost all of the cascading failures." | [r/aiagents](https://www.reddit.com/r/aiagents/comments/1rpq0cy/lessons_from_running_a_12_agent_coordination/) |
| **Token and cost budgets: smallest model that passes, escalate when it fails** | Same poster: using the largest model at every stage took cost per output from about $0.02 to about $0.30. Using the smallest model that clears validation, and escalating only on failure, brought it to about $0.04. | [same](https://www.reddit.com/r/aiagents/comments/1rpq0cy/lessons_from_running_a_12_agent_coordination/) |
| **One human checkpoint at the critical point** | Same poster: fully autonomous runs had about an 8% error rate. One human review step at the critical point brought it under 1%. | [same](https://www.reddit.com/r/aiagents/comments/1rpq0cy/lessons_from_running_a_12_agent_coordination/) |
| **Least privilege, enforced outside the model** | "Least privilege per tool call," "allow-lists over deny-lists," approval gates "on the irreversible and the expensive… not on every step, or people just rubber-stamp," per-capability budgets, and "Enforcement outside the model." | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1wtbl08/stop_trying_to_prompt_your_way_to_agent_safety/) |
| **Budget checks must reserve, then commit** | If two parallel tool calls both read the remaining budget, both pass and you overspend. "Reserve then commit, the way you would hold funds, rather than check then act." | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1wiu6wi/how_do_you_actually_stop_an_agent_before_it_does/) |
| **Durability and idempotency matter more than the framework** | "No durable state between steps so a crash lost everything, no idempotency so retries double-acted, and no observability." Also: if the workflow is mostly a known sequence, a plain state machine that calls an LLM at set steps is easier to debug and cheaper. | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1twixwr/which_framework_feels_most_productionready_today/) |
| **A single green run tells you little** | The poster says pass^k variance is large: the same agent scored 15–25 points lower on pass^4 than pass^1. They also say 2026 audits found LLM judges wrong more than half the time. The audits weren't linked, so treat that as **[unverified]**. | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/) |
| **"30 agents" in production** | Search summaries say these threads stress runtime loop and tool-call limits, per-agent budgets, cost tracking per agent, state that persists across restarts, and audit trails. **[unverified — I did not open the post bodies]** | [r/CreatorsAI](https://www.reddit.com/r/CreatorsAI/comments/1ud43qm/30_agents_in_production_for_6_months_the/) · [r/AI_Agents orchestrator for 30 sessions](https://www.reddit.com/r/AI_Agents/comments/1rfwt3p/i_built_an_orchstrator_that_manages_30_agent/) |

Industry counterweights:
- **Multi-agent setups cost a lot of tokens.** Anthropic reports that agents use about 4× the tokens of chat, and multi-agent systems about 15×. They only pay off on high-value, parallel, breadth-first tasks. Delegation needs "a concrete objective, boundaries, output format, and tool guidance." The lead agent saves its plan to memory so it survives context truncation. ([Simon Willison's excerpt of Anthropic's post](https://simonwillison.net/2025/Jun/14/multi-agent-research-system/), [ByteByteGo summary](https://blog.bytebytego.com/p/how-anthropic-built-a-multi-agent))
- **Keep writes on a single thread.** Cognition argues for sharing full context and avoiding parallel agents that make conflicting implicit decisions ([Don't Build Multi-Agents](https://cognition.com/blog/dont-build-multi-agents)). Their follow-up says multi-agent works when the extra agents contribute read-only work (search, review, analysis) and writes stay on one thread ([Multi-Agents: What's Actually Working](https://cognition.com/blog/multi-agents-working); that follow-up is summarized from search, **[unverified]**).

---

## 2. Enterprise architecture patterns

### 2.1 Multi-agent orchestration patterns
- **Control plane (orchestrator-worker, workflow-defined).** The orchestrator routes work and tracks heartbeats. What happens next is defined in workflow code, not decided by a supervisor LLM ([r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1sz6s04/six_months_running_multiagent_in_production_the/)). OpenTelemetry's GenAI conventions draw the same line: `invoke_workflow` when the application defines control flow (e.g., LangGraph `StateGraph`, CrewAI `Crew`) versus `invoke_agent` when an LLM drives it through tool calls ([OTel GenAI agent spans](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md)).
- **A control plane decides five things per action.** One vendor write-up lists identity, scoped credential, budget check, environment policy, and staged approval (or a pre-approved action class) before execution ([NeuBird](https://neubird.ai/resources/governing-agent-sprawl-control-plane)). AWS separates the identity question ("what may this identity ever touch") from runtime intent ("what may this agent do right now"), and puts a deterministic policy gate at the tool gateway, outside the agent ([AWS Builder Center](https://builder.aws.com/content/3GZuvm6Yxk1dAbPqtplzoDuq96I/why-iam-alone-isnt-enough-for-ai-agents-building-runtime-governance-on-amazon-bedrock-agentcore)).
- **Builder / Verifier.** The builder proposes a concrete, resource-scoped plan. An isolated verifier and the execution gateway check it before anything runs ([r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/), [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1wtbl08/stop_trying_to_prompt_your_way_to_agent_safety/)).
- **Research sub-agents.** A lead agent spins up parallel sub-agents, each with its own context. Effort is scaled to the question: Anthropic's prompt rules give 1 agent and 3–10 tool calls for a fact check, 2–4 subagents for a comparison, and 10+ for complex research ([ByteByteGo](https://blog.bytebytego.com/p/how-anthropic-built-a-multi-agent)). Sub-agents are read-only, and the lead agent keeps the write.
- **Adversarial debate before a decision.** TradingAgents has Bull and Bear researchers argue, a manager synthesize, and a risk team constrain the result ([arXiv 2412.20138](https://arxiv.org/html/2412.20138v7)). AI-POS can reuse this as a "scale case vs kill case" debate for each venture.

### 2.2 LangGraph for stateful, long-running, human-in-the-loop work
- `interrupt()` plus a durable checkpointer (e.g., `AsyncPostgresSaver`) saves graph state, survives restarts and redeploys, and resumes with `Command(resume=...)` on the same `thread_id`, without re-running earlier nodes. One team added approval SLA timeouts by querying Postgres for interrupted threads ([r/LangChain](https://www.reddit.com/r/LangChain/comments/1t2wiog/built_a_production_incident_response_agent_with/); docs: [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), [Checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers)).
- **Idempotency.** A node re-runs from its start on resume or retry. Keep side effects before an interrupt idempotent, or move them after it. Use durable idempotency keys derived from state, e.g., `f"charge:{state['order_id']}"` ([Fault tolerance](https://docs.langchain.com/oss/python/langgraph/fault-tolerance), [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts); doc wording summarized from search).

### 2.3 Framework comparison (short)
| Framework | Strength | Caveat | Source |
|---|---|---|---|
| **LangGraph** | You own the state object and the transitions. Typed state, checkpoints, interrupts, rerunning one node at a time. Practitioners pick it "for anything with more than a few steps or where audit trails matter." | Verbose ("simple things take more code than they should") | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1twixwr/which_framework_feels_most_productionready_today/), [r/LangChain](https://www.reddit.com/r/LangChain/comments/1wmafge/langgraph_vs_crewai_for_multiagent_handoffs_which/) |
| **CrewAI** | Fast to build role/task teams. Now has checkpointing (`checkpoint=True`, `from_checkpoint`, JSON/SQLite providers, fork lineage) and Flow `@persist`. | Automatic checkpoint writes are best-effort: "a failed write is logged and the run continues." One practitioner says it "silently swallows schema mismatches." The role abstraction hides control flow. | [CrewAI Checkpointing docs](https://docs.crewai.com/edge/en/concepts/checkpointing), [Flow state](https://docs.crewai.com/edge/en/guides/flows/mastering-flow-state), [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1twixwr/which_framework_feels_most_productionready_today/) |
| **AutoGen / AG2** | Conversational multi-agent topologies | "3+ agents gets hard to reason about fast"; weaker for deterministic pipelines | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1twixwr/which_framework_feels_most_productionready_today/) |
| **OpenAI Agents SDK** | Small surface. Handoffs exposed as tools with a typed `input_type` and an `input_filter`. Tracing on by default, including handoff and guardrail spans. | Input guardrails run only on the first agent and output guardrails only on the last, so use tool guardrails for checks between steps. Tracing isn't available under Zero Data Retention. | [Handoffs](https://openai.github.io/openai-agents-python/handoffs/), [Guardrails](https://openai.github.io/openai-agents-python/guardrails/), [Tracing](https://openai.github.io/openai-agents-python/tracing/) |

**Recommendation:** use LangGraph as the AI-POS control plane, with Postgres checkpointing, typed state, and `interrupt()` gates. Wrap the money and send tools in a policy gateway. Use lighter agents (any SDK) only as workers inside nodes.

### 2.4 Observability and audit trails
- **Per-span tracing misses what goes wrong at handoffs.** Emit a separate `handoff.{from}.{to}` event with the payload sent and the payload received, and diff them ([r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1t0g8ys/multiagent_workflows_are_failing_silently_in_prod/)).
- **Use the OpenTelemetry GenAI conventions** (`gen_ai.operation.name`, `gen_ai.agent.name`, `gen_ai.agent.id`, `gen_ai.agent.version`, `gen_ai.conversation.id`) so traces stay portable between backends. Status: Development ([OTel](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md)). The conventions list CrewAI, LangChain, OpenAI Agents, AutoGen and Pydantic AI as supporting libraries ([report](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/reference/reports/invoke-agent-internal-span.md)).
- **Backends.** LangSmith is named in production use above. Langfuse is a common OTel-compatible open-source option, but I did not verify its docs this pass **[unverified]**. The OpenAI Agents SDK traces agent, generation, function, guardrail and handoff spans by default ([Tracing](https://openai.github.io/openai-agents-python/tracing/)).
- **Audit trail.** Every decision record carries who acted (agent identity plus the delegated human authority), the inputs and their provenance, the policy decision, the approver, and the result ([NeuBird](https://neubird.ai/resources/governing-agent-sprawl-control-plane)).

---

## 3. Open-source repos and what to borrow

No star counts or activity figures were verified, so none are given.

| Repo | What it is (verified from repo or paper text unless marked) | Borrow for AI-POS |
|---|---|---|
| [LangGraph docs / examples](https://docs.langchain.com/oss/python/langgraph/interrupts) | `StateGraph`, checkpointers, `interrupt()` / `Command(resume)`, fault tolerance | The control plane itself: durable threads, one per venture or decision, plus HITL gates |
| [CrewAI](https://docs.crewai.com/edge/en/concepts/checkpointing) | Role/task crews; checkpoints with lineage and fork | Forking checkpoints to run what-if scenarios on venture plans; quick prototyping of worker crews |
| [virattt/ai-hedge-fund](https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/main.py) | LangGraph graph: analysts run in parallel → `risk_management_agent` → `portfolio_manager`. The risk node computes limits in plain code ([risk_manager.py](https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/agents/risk_manager.py)). The PM computes allowed actions deterministically (`compute_allowed_actions`) before the LLM chooses ([portfolio_manager.py](https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/agents/portfolio_manager.py)) | **Most transferable pattern:** code computes the feasible set (budget left, hours left, caps), then the LLM picks inside it. Risk is a node that always runs, never an optional agent. |
| [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents/) | Paper: analyst team → Bull/Bear debate → trader → risk team ([arXiv](https://arxiv.org/html/2412.20138v7)). The current README describes specialist sub-agents in their own context, user-defined agents and skills as Markdown, and says it "does not place trades." | Scale-vs-kill debate; skills as Markdown files; research is kept apart from execution |
| [AI4Finance-Foundation/FinRobot](https://github.com/AI4Finance-Foundation/FinRobot/) | Apache-2.0 agent platform that pairs LLM reasoning with deterministic financial computation; V2 desktop uses PydanticAI/FastAPI **[from search summary, unverified]** | LLMs explain, code calculates. Don't let models do arithmetic on venture P&L. |
| [DataBassGit/AgentForge](https://github.com/DataBassGit/AgentForge) | Low-code, YAML-defined multi-agent "Cogs" with shared memory **[from search summary, unverified]**. Other repos also use the name (e.g., [HamzaElSousi/agentforge](https://github.com/HamzaElSousi/agentforge), described as having cost caps and tracing, also **[unverified]**) | Declarative agent and workflow definitions you can version and diff |
| "30 agents" | No single canonical repo found. The closest matches are the Reddit threads in section 1 and repos like [gtlpanda/PandaStack](https://github.com/gtlpanda/PandaStack), described as using evidence-based gates and human merge approval **[unverified]** | Per-agent budgets, receipts, a reviewer separate from the builder |

---

## 4. AI-POS recommendations: running a portfolio of AI-native micro-ventures

### 4.1 Reference architecture (layers)
1. **Data layer (system of record).** One ledger per venture: revenue, costs, LLM spend, operator hours, pipeline, users, trading-experiment P&L. Each metric row records its source, when it was fetched, and how it was computed.
2. **Control plane.** A LangGraph orchestrator with one durable thread per venture plus a portfolio-level thread. It owns routing, budgets, approvals and the decision log.
3. **Workers per venture.** Research sub-agents (read-only), builder agents (consulting deliverables, SaaS code, course content, strategy code), verifier/QA agents, and paper-trading or sandbox runners.
4. **Policy gateway.** Every write, spend and send passes through it: least privilege, allow-lists, reserve-then-commit budgets, approval gates.
5. **Memory.** A shared, scoped store (decisions, runbooks, per-venture theses and kill criteria) rather than isolated memory per agent ([r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1sz6s04/six_months_running_multiagent_in_production_the/)).
6. **Observability.** OTel GenAI spans, handoff diff events, and cost per agent and per venture.
7. **Decision loop.** Weekly: collect → validate → compute the feasible set → scale/kill debate → verifier → operator approval → execute → log result → compare against kill criteria.

### 4.2 Decision intelligence: allocating capital and time, and kill criteria
- **Write kill criteria as "states and dates" before the evidence comes in.** "If by (date), I have/haven't (reached a particular state), I'll quit" (Annie Duke via [First Round Review](https://review.firstround.com/grit-or-quit-tactical-advice-for-founders-facing-tough-company-building-decisions/)). Kill criteria "work only if written before the evidence arrives… Written later, they bend to fit" ([ColdAI stage-gate funding](https://coldai.org/capabilities/business-building/stage-gate-funding/)).
- **A criterion only binds if it has four parts:** a threshold, a measurement method, a date, and an owner who isn't the person who built the thing ([Terence Kok](https://terencekok.com/blog/stage-gates-for-ai-pilot-funding/)). In AI-POS, the measurement owner is the Verifier agent plus the data layer, never the venture's builder agent.
- **Stage gates release tranches.** For example: thesis → problem validated → solution validated → early traction → scale. Any gate can end in a stop ([ColdAI](https://coldai.org/capabilities/business-building/stage-gate-funding/)). Example gate rubrics at 30/60/90 days: minimum sample size, activation, retention slope, CAC payback ([Presta studio playbook](https://wearepresta.com/startup-studio-playbook/); its numbers are illustrative and need calibrating for each venture type).
- **Review cadence with an outside check.** Review the criteria on a fixed cadence with an outside advisor to resist "I can just tweak it" ([First Round](https://review.firstround.com/grit-or-quit-tactical-advice-for-founders-facing-tough-company-building-decisions/)). In AI-POS, the isolated "refute this" verifier plays the advisor, and the operator signs off.
- **Allocation mechanics (borrowed from ai-hedge-fund).** Code computes each venture's remaining cash and hour budget and its caps (the feasible set). The LLM ranks and proposes within it. Overrides of a kill criterion must be written down with reasons, and should be rare ([ColdAI](https://coldai.org/capabilities/business-building/stage-gate-funding/)).
- **Time is a budget like money.** Track operator hours per venture next to dollars and tokens. Apply the same reserve-then-commit logic to calendar time ([r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1wiu6wi/how_do_you_actually_stop_an_agent_before_it_does/)).

### 4.3 Data provenance and accuracy
- Every metric carries `source`, `fetched_at`, `method` and `confidence`. Agents may cite only ledger rows, not numbers they recall.
- **Validate where the data enters and fail loudly.** Never let schema coercion turn missing data into zeros or nulls ([r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1t0g8ys/multiagent_workflows_are_failing_silently_in_prod/)).
- **Deterministic code does the math** (P&L, CAC, payback, hours), as FinRobot and ai-hedge-fund both do ([ai-hedge-fund risk_manager.py](https://github.com/virattt/ai-hedge-fund/blob/ce97159f/src/agents/risk_manager.py)).
- For trading experiments, keep TradingAgents' boundary: research and paper trading are separate from any live execution ([TradingAgents README](https://github.com/TauricResearch/TradingAgents/)).

### 4.4 QA and evaluation loops
- A Builder → Verifier stage on every deliverable, with hidden criteria and a "refute this" brief ([r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/)).
- **Start evals early with a small set of realistic tasks plus human review** (Anthropic started with about 20 queries; [summary](https://simonwillison.net/2025/Jun/14/multi-agent-research-system/)). Track pass^k across several runs, not a single green run.
- Don't trust LLM judges blindly. Spot-check them against human labels.
- Schema validation with rollback to the last valid checkpoint ([r/aiagents](https://www.reddit.com/r/aiagents/comments/1rpq0cy/lessons_from_running_a_12_agent_coordination/)).

### 4.5 Human-in-the-loop gates
- Gate only what is irreversible or expensive: spending money, outbound client or customer messages, publishing, live trades, killing or scaling a venture. Gating every step leads to rubber-stamping ([r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1wtbl08/stop_trying_to_prompt_your_way_to_agent_safety/)).
- Implement gates as LangGraph `interrupt()` with a Postgres checkpointer and approval SLAs/timeouts ([r/LangChain](https://www.reddit.com/r/LangChain/comments/1t2wiog/built_a_production_incident_response_agent_with/)).
- Put one strong human checkpoint at the critical point of each loop (the 8% → <1% anecdote: [r/aiagents](https://www.reddit.com/r/aiagents/comments/1rpq0cy/lessons_from_running_a_12_agent_coordination/)).

### 4.6 Handoff contracts (typed schemas)
Each handoff is a versioned Pydantic model with: `task_id`, `venture_id`, `objective`, `boundaries`, `acceptance_criteria`, `output_schema`, `inputs[]` (with provenance), `budget` (tokens, $, hours), `deadline`, `terminal_states`, `idempotency_key`, and `schema_version`. The gist below lists failure modes this covers: hidden context, missing acceptance criteria, no terminal state ([handoff protocols gist](https://gist.github.com/prasad-kumkar/d828199de59a83855f616e558664f156)). The delegation fields follow Anthropic's list (objective, boundaries, format, tools) ([ByteByteGo](https://blog.bytebytego.com/p/how-anthropic-built-a-multi-agent)). The OpenAI SDK's `input_type` / `input_filter` is a lighter version of the same idea ([Handoffs](https://openai.github.io/openai-agents-python/handoffs/)). Completion is an acknowledged write with a receipt ([r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/)).

### 4.7 Anti-patterns
| Anti-pattern | Why it hurts | Source |
|---|---|---|
| Agents chatting directly with each other, or a long-lived supervisor LLM | Drift, no audit trail, can't be cancelled, doesn't survive restarts | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1sz6s04/six_months_running_multiagent_in_production_the/) |
| "Add another agent" to fix a failure | Adds seams. Most failures are coordination problems, not capability problems. | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/) |
| Safety rules written only in the prompt ("don't spend over $X") | "The model can rationalize its way past a line written in text" | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1wtbl08/stop_trying_to_prompt_your_way_to_agent_safety/) |
| Check-then-act budgets | Parallel calls overspend | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1wiu6wi/how_do_you_actually_stop_an_agent_before_it_does/) |
| Treating "done" as the absence of an error | Stale records; finished work gets re-budgeted | [r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1ulcleg/in_practice_our_multiagent_failures_were_almost/) |
| Kill criteria written after the results come in, or set by the builder | Thresholds bend to fit the results | [ColdAI](https://coldai.org/capabilities/business-building/stage-gate-funding/), [Terence Kok](https://terencekok.com/blog/stage-gates-for-ai-pilot-funding/) |
| Using multi-agent for low-value or tightly dependent tasks | About 15× the tokens of chat; parallel writers make conflicting choices | [Anthropic via Willison](https://simonwillison.net/2025/Jun/14/multi-agent-research-system/), [Cognition](https://cognition.com/blog/dont-build-multi-agents) |
| Relying on CrewAI auto-checkpoints for critical state | Auto writes are best-effort; a failed write is only logged | [CrewAI docs](https://docs.crewai.com/edge/en/concepts/checkpointing) |
| Side effects with no idempotency key before an interrupt or retry | Nodes re-run, so actions happen twice | [LangGraph fault tolerance](https://docs.langchain.com/oss/python/langgraph/fault-tolerance) |
| Biggest model at every step | Cost per output went from about $0.02 to about $0.30 in one report | [r/aiagents](https://www.reddit.com/r/aiagents/comments/1rpq0cy/lessons_from_running_a_12_agent_coordination/) |

### 4.8 Roadmap (30/60/90 days)
- **Days 1–30:** venture ledger with provenance fields; typed handoff schema v1; LangGraph control plane with Postgres checkpointer; policy gateway (allow-lists, budgets, `interrupt()` for spend and sends); OTel spans plus handoff diff events; kill criteria written for every current venture.
- **Days 31–60:** Builder/Verifier on all deliverables; first eval set (about 20 real tasks per venture type) with pass^k tracking; read-only research sub-agents; weekly portfolio decision loop with code-computed feasible sets.
- **Days 61–90:** stage-gate reviews with scale/kill debate plus verifier plus operator sign-off; cost and hour budgets per agent and per venture, routing to the smallest model that passes; forked what-if scenarios; dashboards on cost, error rate and gate results.

---

## Gaps and things to flag
- **No star counts or repo activity were verified**, so none are reported.
- "30 agents" has no single canonical repo. The Reddit threads and PandaStack details are from search summaries only.
- FinRobot V2 details, AgentForge features, Cognition's follow-up post, and the Langfuse/OTel integration were not read first-hand.
- The MAST percentages and the LLM-judge error claim come from a Reddit post, not a direct read of the paper or audits.
- Sources specific to one person running several AI-run micro-ventures were thin. The stage-gate and kill-criteria material comes from venture-studio and corporate-pilot practice and has been adapted here.
- AutoGen/AG2 coverage rests on one practitioner's comment; I didn't review its docs.
