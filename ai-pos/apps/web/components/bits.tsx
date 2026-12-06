import type { Alert, BudgetSlice } from "@/lib/types";

const healthTone: Record<string, string> = {
  ok: "text-moss border-moss",
  watch: "text-amber border-amber",
  critical: "text-rust border-rust",
};

export function Pill({ children, tone }: { children: string; tone?: string }) {
  return <span className={`pill ${tone || "text-muted border-line"}`}>{children}</span>;
}

export function Health({ value }: { value: string }) {
  return <Pill tone={healthTone[value] || "text-muted"}>{value}</Pill>;
}

export function BudgetBar({ label, slice }: { label: string; slice: BudgetSlice }) {
  const cap = Number(slice.cap) || 0;
  const committed = Number(slice.committed) || 0;
  const reserved = Number(slice.reserved) || 0;
  const committedPct = cap > 0 ? Math.min(100, (committed / cap) * 100) : 0;
  const reservedPct = cap > 0 ? Math.min(100 - committedPct, (reserved / cap) * 100) : 0;
  return (
    <div>
      <div className="mb-1 flex justify-between font-mono text-[11px] text-muted">
        <span>{label}</span>
        <span>
          {trim(slice.committed)} committed · {trim(slice.reserved)} reserved · {trim(slice.cap)} cap
        </span>
      </div>
      <div className="bar" aria-hidden>
        <span className="committed" style={{ width: `${committedPct}%` }} />
        <span className="reserved" style={{ width: `${reservedPct}%` }} />
      </div>
    </div>
  );
}

export function Alerts({ alerts }: { alerts: Alert[] }) {
  if (!alerts.length) return <p className="text-sm text-muted">No alerts.</p>;
  return (
    <ul className="space-y-1">
      {alerts.map((alert) => (
        <li key={`${alert.code}-${alert.message}`} className={alert.level === "critical" ? "text-rust" : "text-amber"}>
          {alert.message}
        </li>
      ))}
    </ul>
  );
}

export function trim(value: string) {
  const number = Number(value);
  if (Number.isNaN(number)) return value;
  return number.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

export function when(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
