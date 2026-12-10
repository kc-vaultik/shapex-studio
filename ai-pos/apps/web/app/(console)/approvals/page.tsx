import { ApprovalActions } from "@/components/actions";
import { Pill, when } from "@/components/bits";
import { aipos } from "@/lib/aipos";
import type { Approval } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function ApprovalsPage() {
  const approvals = await aipos<Approval[]>("/console/approvals");
  const pending = approvals.filter((row) => row.status === "pending");
  const settled = approvals.filter((row) => row.status !== "pending");
  return (
    <main>
      <p className="font-mono text-xs uppercase tracking-[0.16em] text-muted">Gates</p>
      <h1 className="text-3xl">Approvals</h1>
      <p className="mt-2 max-w-2xl text-sm text-muted">
        Spend, external sends, scale, kill, and budget changes wait here. Approve runs the tool once. Reject leaves it uncalled.
      </p>
      <div className="mt-6 space-y-4">
        {pending.length === 0 ? <p className="text-muted">Nothing is waiting.</p> : null}
        {pending.map((row) => (
          <article key={row.id} className="rounded-xl border border-line bg-card p-5">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xl">{row.venture_name}</h2>
              <Pill>{row.venture_stage}</Pill>
              <Pill tone="text-amber border-amber">{row.action_class}</Pill>
            </div>
            <p className="mt-2 text-sm">{row.objective}</p>
            <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2">
              {Object.entries(row.args || {}).map(([key, value]) => (
                <div key={key}>
                  <dt className="font-mono text-[11px] uppercase text-muted">{key}</dt>
                  <dd>{String(value)}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-2 font-mono text-xs text-muted">timeout {when(row.timeout_at)}</p>
            <div className="mt-4">
              <ApprovalActions id={row.id} actionClass={row.action_class} />
            </div>
          </article>
        ))}
      </div>
      {settled.length ? (
        <section className="mt-10">
          <h2 className="text-lg">Recent decisions</h2>
          <ul className="mt-2 space-y-1 text-sm text-muted">
            {settled.slice(0, 8).map((row) => (
              <li key={row.id}>
                {row.venture_name} · {row.action_class} · {row.status}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </main>
  );
}
