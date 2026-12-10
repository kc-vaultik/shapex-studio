import { Alerts, BudgetBar, Health, Pill, when } from "@/components/bits";
import { BudgetForm, CadenceForm, ConfirmDraft, DirectiveForm, GoalForm, PauseToggle, PriorityForm, ProposalButtons, RepoForm } from "@/components/actions";
import { aipos } from "@/lib/aipos";
import type { Unit } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function VenturePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const unit = await aipos<Unit>(`/console/ventures/${id}`);
  return (
    <main className="space-y-8">
      <header>
        <p className="font-mono text-xs uppercase tracking-[0.16em] text-muted">Unit</p>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <h1 className="text-3xl">{unit.name}</h1>
          <Health value={unit.health} />
          <Pill>{unit.stage}</Pill>
          <Pill>{unit.status}</Pill>
        </div>
        <p className="mt-2 text-sm text-muted">
          {unit.venture_type} · {unit.bucket || "bucket unset"} · {unit.slug || "no slug"} · {unit.loops ? `${unit.cadence} loop` : "loop off"}
        </p>
      </header>

      <section className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-line bg-card p-5">
          <h2 className="text-lg">Goal</h2>
          {unit.goal_draft?.proposed ? (
            <div className="mt-3 rounded-md border border-line p-3 text-sm">
              <p className="font-mono text-xs uppercase tracking-wide text-muted">Proposed, not confirmed</p>
              <p className="mt-2">{unit.goal_draft.text}</p>
              <div className="mt-3">
                <ConfirmDraft ventureId={unit.id} kind="goal" />
              </div>
            </div>
          ) : null}
          <div className="mt-3">
            <GoalForm ventureId={unit.id} thesis={unit.thesis} />
          </div>
        </div>
        <div className="space-y-4 rounded-xl border border-line bg-card p-5">
          <h2 className="text-lg">Operator controls</h2>
          <div className="flex flex-wrap items-center gap-4">
            <PauseToggle ventureId={unit.id} status={unit.status} />
            <PriorityForm ventureId={unit.id} priority={unit.priority} />
            <CadenceForm ventureId={unit.id} cadence={unit.cadence} />
          </div>
          <Alerts alerts={unit.alerts} />
        </div>
      </section>

      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Directives</h2>
        <ul className="mt-3 space-y-2 text-sm">
          {unit.directives.length === 0 ? <li className="text-muted">None yet.</li> : null}
          {unit.directives.map((item) => (
            <li key={item.id} className="border-b border-line pb-2">
              <span className="font-mono text-xs text-muted">{when(item.created_at)}</span>
              <p>{item.text}</p>
            </li>
          ))}
        </ul>
        <div className="mt-3">
          <DirectiveForm ventureId={unit.id} />
        </div>
      </section>

      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Budget</h2>
        <div className="mt-3 space-y-3">
          <BudgetBar label="USD" slice={unit.budgets.usd} />
          <BudgetBar label="Hours" slice={unit.budgets.operator_hours} />
        </div>
        <div className="mt-4">
          <BudgetForm ventureId={unit.id} />
        </div>
      </section>

      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Kill criteria</h2>
        <table className="mt-3 w-full text-left text-sm">
          <thead className="text-xs uppercase tracking-wide text-muted">
            <tr>
              <th className="py-1">Threshold</th>
              <th>Measurement</th>
              <th>Date</th>
              <th>Owner</th>
              <th>Status</th>
              <th>Days</th>
            </tr>
          </thead>
          <tbody>
            {unit.kill_criteria.map((row) => (
              <tr key={row.id} className="border-t border-line">
                <td className="py-2 pr-3">{row.threshold}</td>
                <td className="pr-3">
                  {row.measurement.method}
                  <span className="block font-mono text-xs text-muted">{row.measurement.ledger_selector}</span>
                </td>
                <td className="pr-3 font-mono text-xs">{when(row.deadline)}</td>
                <td className="pr-3">{row.owner_role}</td>
                <td className="pr-3">
                  {row.status}
                  {row.status === "proposed" ? (
                    <div className="mt-1">
                      <ConfirmDraft ventureId={unit.id} kind="kill" criterionId={row.id} />
                    </div>
                  ) : null}
                </td>
                <td className="font-mono">{row.days_remaining}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Product repo</h2>
        <p className="mt-2 text-sm text-muted">
          {unit.repo_url || "No product repo yet. GitHub activity stays disconnected until you set one."}
        </p>
        <div className="mt-3">
          <RepoForm ventureId={unit.id} repoUrl={unit.repo_url} />
        </div>
      </section>

      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Connectors</h2>
        {unit.connectors.length === 0 ? (
          <p className="mt-3 text-sm text-muted">No connector run yet. The daily loop writes one when this unit is active.</p>
        ) : (
          <ul className="mt-3 space-y-2 text-sm">
            {unit.connectors.map((row) => (
              <li key={row.connector} className="border-b border-line pb-2">
                <span className="font-mono">{row.connector}</span> · {row.status}
                <span className="block text-muted">{row.detail}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Propose scale or kill</h2>
        <p className="mt-1 text-sm text-muted">This opens a human gate. The stage does not move until you approve it.</p>
        <div className="mt-3">
          <ProposalButtons ventureId={unit.id} actions={unit.legal_proposals} />
        </div>
      </section>

      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Work</h2>
        <table className="mt-3 w-full text-left text-sm">
          <thead className="text-xs uppercase tracking-wide text-muted">
            <tr>
              <th className="py-1">Objective</th>
              <th>Status</th>
              <th>Handoff</th>
              <th>Receipt</th>
            </tr>
          </thead>
          <tbody>
            {unit.work_items.map((work) => (
              <tr key={work.id} className="border-t border-line">
                <td className="py-2 pr-3">{work.objective}</td>
                <td className="pr-3 font-mono text-xs">{work.status}</td>
                <td className="pr-3 font-mono text-xs">{work.handoff_status || "—"}</td>
                <td className="font-mono text-xs">
                  {work.receipt ? (work.receipt_acknowledged ? "acknowledged" : "awaiting ack") : "none"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Agent runs</h2>
        <ul className="mt-3 space-y-2 text-sm">
          {unit.agent_runs.length === 0 ? <li className="text-muted">No runs yet.</li> : null}
          {unit.agent_runs.map((run) => (
            <li key={run.id} className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
              <span>
                {run.agent_name}
                {run.output && "pass" in run.output ? ` · verifier ${run.output.pass ? "pass" : "fail"}` : ""}
              </span>
              {run.trace_url ? (
                <a className="font-mono text-xs text-pine underline" href={run.trace_url} target="_blank" rel="noreferrer">
                  Phoenix {run.trace_id?.slice(0, 10)}
                </a>
              ) : (
                <span className="text-muted">no trace</span>
              )}
            </li>
          ))}
        </ul>
      </section>

      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Ledger</h2>
        <table className="mt-3 w-full text-left text-sm">
          <thead className="text-xs uppercase tracking-wide text-muted">
            <tr>
              <th className="py-1">Metric</th>
              <th>Value</th>
              <th>Source</th>
              <th>Freshness</th>
            </tr>
          </thead>
          <tbody>
            {unit.ledger.map((row) => (
              <tr key={row.id} className="border-t border-line">
                <td className="py-2 pr-3">{row.metric}</td>
                <td className="pr-3 font-mono">
                  {row.value} {row.unit}
                </td>
                <td className="pr-3">
                  {row.source}
                  <span className="block font-mono text-xs text-muted">{row.method}</span>
                </td>
                <td className="font-mono text-xs">{row.freshness}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}
