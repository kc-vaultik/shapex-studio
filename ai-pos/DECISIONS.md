# Decisions

These are the places this implementation extends or interprets the spec instead of silently picking a third design.

## Home of the code

ARCHITECTURE.md §1.1 recommends a new repository and says not to implement inside shapex-studio. The operator overrode that and asked for a self-contained `ai-pos/` tree in this repo. Nothing under `backend/`, `frontend/`, or `studio-demo/` was refactored. The ShapeX adapter (`src/aipos/integrations/shapex.py`) accepts a plain dict of public idea scores and does not import shapex-studio.

## `context` on the handoff envelope

ARCHITECTURE.md §8.1 lists the required handoff fields and does not name `context`. §17's acceptance test rejects a handoff whose `context` is missing or null (the silent-null failure mode). Both are enforced: every §8.1 field is required, and `context` must be a non-empty object. `{}` is rejected as well, because the same failure mode was coercion into an empty object. This extends §8.1; it does not drop a non-negotiable.

## Budget rejection is HTTP 409

The build prompt allows 409 or 402. Overspend returns **409** with `code: BUDGET_EXCEEDED`.

## Phoenix when the image cannot be pulled

This environment has no Docker daemon, so the Phoenix image could not be pulled or run. That is the spec's allowed substitute case. Traces are still exported:

- an in-memory exporter (what the acceptance test asserts),
- a JSONL file exporter (`AIPOS_TRACE_FILE`),
- a best-effort OTLP HTTP exporter when `AIPOS_OTLP_ENDPOINT` is set.

A failed OTLP send does not drop the file or memory export. `docker-compose.yml` still defines `phoenix` for machines that have Docker. GenAI semantic-convention names are treated as Development status.

## Pull request

BUILD_PROMPT.md §10 says not to push, so an agent would not create a remote on its own. The operator explicitly asked for a branch named `ai-pos` and a pull request against the default branch. The branch and PR exist for that reason.

## Money and the work-item hold

USD, hours, and token counts are `Decimal` / integers in Python and `NUMERIC` in Postgres. Model calls draw their USD from the work item's existing reservation (`consumed_amount`) instead of opening a second hold, so an estimate that equals the venture cap can still pay for the fake model. The account-level hold stays until the completion ack, which commits the consumed amount and releases the rest. Until that ack, a new work item cannot treat the hold as free capacity.

Replan of an acknowledged item is also rejected (`ALREADY_DONE`). Acknowledgement means the work is done, not that it becomes not-started again. The pre-ack failure is `ACK_REQUIRED`.

The race test locks the venture **account** cap with `SELECT … FOR UPDATE`. Stage and bucket caps are applied by the feasible-set computer at enqueue and weekly-plan time, which is a tighter ceiling than the raw account for an `idea` in `experiment`.

## $0 hosting

Fly and Railway configs stay in the tree as paid alternatives. The path that is actually $0 is Neon (pooled app URL, direct URL for Alembic and the LangGraph checkpointer, SSL required), a Render free web service (`render.yaml`) that does not run an in-process scheduler, a GitHub Actions cron that calls `POST /schedule/daily` and `POST /schedule/weekly`, and Vercel Hobby for `ai-pos/apps/web`. The free model path is Gemini through `https://generativelanguage.googleapis.com/v1beta/openai/` with model `gemini-3.8-flash`. Groq and any other OpenAI-compatible host use the same client with a different base URL. Model calls are serialized and 429/503 responses back off before they fail. Limits quoted in the README were taken from the vendor docs on 2026-12-08.

## Active portfolio and zero cash caps

The owner corrected the portfolio after discovery, then picked the third unit. Autonomous loops run for Nyumba (`nyumba`), ShapeX AutoTrader (`shapex-autotrader`), and Typedrail (`typedrail`). Options swing paper engine, ALOT, BitLoop, and every other discovered unit are `status: hold` with `cadence: off`. Typedrail's goal and kill date (2027-02-04) stay drafts until confirmed. Its product repo does not exist yet: `repo_url` is empty, and the console can set a GitHub repository URL without a re-import wiping it. Polar, Stripe, GitHub App installs, and Cloudflare analytics stay `not_connected` and write no facts until credentials exist. A Polar token, once set, reads paid orders. Cloudflare and GitHub App install counts are still not queried.

Every monthly cash cap is the explicit number `0`, including where discovery had `null`. Null meant unset. Unset is stored as zero so a spend cannot slip through a missing cap. Raising a cap is a `raise_budget` interrupt. Re-import does not overwrite a cap the operator already changed.

Discovery left `bucket: null` on every unit. The column is nullable. The feasible set treats a missing bucket as no bucket room, which at a $0 cash cap is the same ceiling. Stages in the file are still the discovery inference (`stage_inferred: true` is kept on the venture). Proposed goals and kill criteria are stored as drafts (`goal_draft`, `KillCriterion.status = proposed`) and are not evaluated until the operator confirms them.

A gated work item with a zero estimate skips the builder and opens `interrupt()` directly. That is the path for a cap change, kill, or scale while the cash cap is still zero. A positive estimate against a zero cap returns 409 `BUDGET_EXCEEDED`.

## Research node

The read-only research node returns ledger claim ids through `ledger.read`. It does not call an LLM and it cannot register spend or send tools. A scripted research model remains available for a later hook; v1 does not invent metrics.

## Dev-only invalid handoff seam

`force_invalid_handoff` on a work item nulls `context` before sender-side validation. It is ignored when `AIPOS_ENV=prod`.

## Operator console

The board, unit page, approval queue, and ops view were pulled forward from the Days 31–60 console milestone because the operator asked for them on this branch. The console is a Next.js app in `apps/web`. It does not hold a second authorization path: a submitted key is compared with `AIPOS_API_KEY`, and a matching session is an httpOnly cookie. Server-side fetches send that same key to FastAPI.

Directives, goals, priority, and pause/resume are allow-listed tools (`record_directive`, `set_goal`, `set_priority`, `set_unit_status`). They still pass the gateway. Scale, kill, and budget-cap changes are work items whose tools are gated, so the stage and the cap move only after `interrupt()` resumes with approve. The tool effect runs inside the gateway transaction.

`AIPOS_SEED_DEMO=1` loads four sample ventures and one real pending send. Pytest forces the flag off so the acceptance database stays empty of that fixture.

## Model routing

`model_allowlist` is ordered smallest-first. `select_model` returns index 0. Escalation is a days 61–90 hook (`src/aipos/routing/models.py`).
