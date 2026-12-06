import { trim, when } from "@/components/bits";
import { aipos } from "@/lib/aipos";
import type { Ops } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function OpsPage() {
  const ops = await aipos<Ops>("/console/ops");
  const live = ops.workflows.filter((row) => ["queued", "running", "awaiting_approval", "completing"].includes(row.status));
  const failed = ops.workflows.filter((row) => ["failed", "rolled_back"].includes(row.status));
  return (
    <main className="space-y-8">
      <header>
        <p className="font-mono text-xs uppercase tracking-[0.16em] text-muted">Control plane</p>
        <h1 className="text-3xl">Ops</h1>
      </header>
      <section className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-line bg-card p-5">
          <h2 className="text-lg">Running</h2>
          <WorkflowList rows={live} empty="No workflows in flight." />
        </div>
        <div className="rounded-xl border border-line bg-card p-5">
          <h2 className="text-lg">Failed</h2>
          <WorkflowList rows={failed} empty="No failed workflows." />
        </div>
      </section>
      <section className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-line bg-card p-5">
          <h2 className="text-lg">Cost by venture</h2>
          <ul className="mt-3 space-y-2 text-sm">
            {ops.cost_by_venture.length === 0 ? <li className="text-muted">No model spend yet.</li> : null}
            {ops.cost_by_venture.map((row) => (
              <li key={row.venture_id || row.venture_name} className="flex justify-between gap-3 font-mono">
                <span>{row.venture_name || "unscoped"}</span>
                <span>
                  ${trim(row.usd)} · {row.input_tokens + row.output_tokens} tok
                </span>
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded-xl border border-line bg-card p-5">
          <h2 className="text-lg">Cost by model</h2>
          <ul className="mt-3 space-y-2 text-sm">
            {ops.cost_by_model.map((row) => (
              <li key={row.model} className="flex justify-between gap-3 font-mono">
                <span>{row.model}</span>
                <span>
                  ${trim(row.usd)} · {row.input_tokens}/{row.output_tokens}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Policy denials</h2>
        <AuditList rows={ops.denials} empty="No denials." />
      </section>
      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Audit log</h2>
        <AuditList rows={ops.audit} empty="No audit rows." />
      </section>
    </main>
  );
}

function WorkflowList({
  rows,
  empty,
}: {
  rows: Ops["workflows"];
  empty: string;
}) {
  if (!rows.length) return <p className="mt-3 text-sm text-muted">{empty}</p>;
  return (
    <ul className="mt-3 space-y-2 text-sm">
      {rows.map((row) => (
        <li key={row.id} className="border-b border-line pb-2">
          <span className="font-mono text-xs text-muted">{row.status}</span>
          <p>
            {row.venture_name}: {row.objective}
          </p>
        </li>
      ))}
    </ul>
  );
}

function AuditList({ rows, empty }: { rows: Ops["audit"]; empty: string }) {
  if (!rows.length) return <p className="mt-3 text-sm text-muted">{empty}</p>;
  return (
    <ul className="mt-3 space-y-2 text-sm">
      {rows.map((row) => (
        <li key={row.id} className="grid gap-1 border-b border-line pb-2 sm:grid-cols-[9rem_1fr]">
          <span className="font-mono text-xs text-muted">
            {row.kind} · {when(row.created_at)}
          </span>
          <span>
            {row.actor}
            {row.venture_name ? ` · ${row.venture_name}` : ""} · {String(row.payload.tool || row.payload.reason || "")}
          </span>
        </li>
      ))}
    </ul>
  );
}
