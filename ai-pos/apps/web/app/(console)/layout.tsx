import Link from "next/link";

import { SignOut } from "@/components/actions";
import { aipos } from "@/lib/aipos";
import type { VentureCard } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function ConsoleLayout({ children }: { children: React.ReactNode }) {
  const overview = await aipos<{ ventures: VentureCard[]; alert_count: number }>("/console/portfolio");
  const waiting = overview.ventures.reduce((sum, venture) => sum + venture.pending_approvals, 0);
  return (
    <div className="min-h-screen md:grid md:grid-cols-[220px_1fr]">
      <aside className="flex flex-col bg-rail px-5 py-6 text-paper md:min-h-screen">
        <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-paper/60">AI-POS</p>
        <p className="mt-1 text-lg">Portfolio desk</p>
        <nav className="mt-8 flex flex-col gap-2 text-sm">
          <Link href="/">Portfolio</Link>
          <Link href="/registry">Registry</Link>
          <Link href="/approvals">Approvals{waiting ? ` (${waiting})` : ""}</Link>
          <Link href="/ops">Ops</Link>
        </nav>
        <p className="mt-8 text-xs text-paper/60">{overview.alert_count} open alerts</p>
        <div className="mt-auto pt-8">
          <SignOut />
        </div>
      </aside>
      <div className="px-5 py-6 md:px-10">{children}</div>
    </div>
  );
}
