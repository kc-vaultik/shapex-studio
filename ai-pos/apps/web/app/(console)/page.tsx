import Link from "next/link";

import { Alerts, BudgetBar, Health, Pill } from "@/components/bits";
import { aipos } from "@/lib/aipos";
import type { VentureCard } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function PortfolioPage() {
  const overview = await aipos<{ ventures: VentureCard[] }>("/console/portfolio");
  return (
    <main>
      <header className="mb-6 flex items-end justify-between gap-4">
        <div>
          <p className="font-mono text-xs uppercase tracking-[0.16em] text-muted">Overview</p>
          <h1 className="text-3xl">Portfolio</h1>
        </div>
        <p className="font-mono text-sm text-muted">{overview.ventures.length} units</p>
      </header>
      {overview.ventures.length === 0 ? (
        <p className="text-muted">No ventures yet. Import the registry or add a unit.</p>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {overview.ventures.map((venture) => (
            <Link key={venture.id} href={`/ventures/${venture.id}`} className="rounded-xl border border-line bg-card p-5 shadow-sm">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-xl">{venture.name}</h2>
                <Health value={venture.health} />
                <Pill>{venture.stage}</Pill>
                <Pill>{venture.status}</Pill>
              </div>
              <p className="mt-1 text-sm text-muted">
                {venture.venture_type} · {venture.bucket || "bucket unset"} · {venture.loops ? `${venture.cadence} loop` : "loop off"} · priority {venture.priority}
              </p>
              <p className="mt-3 text-sm">{venture.thesis}</p>
              <div className="mt-4 space-y-3">
                <BudgetBar label="Cash (USD)" slice={venture.budgets.usd} />
                <BudgetBar label="Operator hours" slice={venture.budgets.operator_hours} />
              </div>
              <div className="mt-4 text-sm">
                {venture.next_kill ? (
                  <p>
                    Kill date in <span className="font-mono">{venture.next_kill.days_remaining}</span> days — {venture.next_kill.threshold}
                  </p>
                ) : (
                  <p className="text-muted">No kill criterion on file.</p>
                )}
              </div>
              <div className="mt-3 text-sm">
                <Alerts alerts={venture.alerts} />
              </div>
            </Link>
          ))}
        </div>
      )}
    </main>
  );
}
