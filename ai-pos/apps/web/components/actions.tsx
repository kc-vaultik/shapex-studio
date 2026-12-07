"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

async function post(path: string, body: unknown) {
  const response = await fetch(`/api/aipos${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = (await response.json().catch(() => ({}))) as { message?: string; status?: string };
  if (!response.ok) throw new Error(payload.message || `Request failed (${response.status})`);
  return payload;
}

function Note({ error, ok }: { error: string | null; ok: string | null }) {
  if (error) return <p className="text-sm text-rust">{error}</p>;
  if (ok) return <p className="text-sm text-moss">{ok}</p>;
  return null;
}

export function DirectiveForm({ ventureId }: { ventureId: string }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="space-y-2"
      onSubmit={async (event) => {
        event.preventDefault();
        setError(null);
        try {
          await post(`/ventures/${ventureId}/directives`, { body: text });
          setText("");
          router.refresh();
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : "Could not save the directive");
        }
      }}
    >
      <textarea
        className="w-full rounded-md border border-line bg-card p-3 text-sm"
        rows={3}
        value={text}
        placeholder="Directive for this unit"
        onChange={(event) => setText(event.target.value)}
        required
      />
      <button className="rounded-md bg-pine px-3 py-1.5 text-sm text-paper" type="submit">
        Send directive
      </button>
      <Note error={error} ok={null} />
    </form>
  );
}

export function GoalForm({ ventureId, thesis }: { ventureId: string; thesis: string }) {
  const router = useRouter();
  const [text, setText] = useState(thesis);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="space-y-2"
      onSubmit={async (event) => {
        event.preventDefault();
        setError(null);
        try {
          await post(`/ventures/${ventureId}/goal`, { thesis: text });
          router.refresh();
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : "Could not update the goal");
        }
      }}
    >
      <textarea
        className="w-full rounded-md border border-line bg-card p-3 text-sm"
        rows={3}
        value={text}
        onChange={(event) => setText(event.target.value)}
        required
      />
      <button className="rounded-md border border-ink px-3 py-1.5 text-sm" type="submit">
        Save goal
      </button>
      <Note error={error} ok={null} />
    </form>
  );
}

export function PriorityForm({ ventureId, priority }: { ventureId: string; priority: number }) {
  const router = useRouter();
  const [value, setValue] = useState(String(priority));
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="flex items-end gap-2"
      onSubmit={async (event) => {
        event.preventDefault();
        setError(null);
        try {
          await post(`/ventures/${ventureId}/priority`, { priority: Number(value) });
          router.refresh();
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : "Could not set priority");
        }
      }}
    >
      <label className="text-sm">
        Priority
        <input
          className="mt-1 block w-24 rounded-md border border-line bg-card px-2 py-1 font-mono"
          type="number"
          min={0}
          max={100}
          value={value}
          onChange={(event) => setValue(event.target.value)}
        />
      </label>
      <button className="rounded-md border border-ink px-3 py-1.5 text-sm" type="submit">
        Update
      </button>
      <Note error={error} ok={null} />
    </form>
  );
}

export function PauseToggle({ ventureId, status }: { ventureId: string; status: string }) {
  const router = useRouter();
  const next = status === "hold" ? "active" : "hold";
  const [error, setError] = useState<string | null>(null);
  return (
    <div>
      <button
        className="rounded-md border border-ink px-3 py-1.5 text-sm"
        type="button"
        onClick={async () => {
          setError(null);
          try {
            await post(`/ventures/${ventureId}/status`, { status: next });
            router.refresh();
          } catch (caught) {
            setError(caught instanceof Error ? caught.message : "Could not change status");
          }
        }}
      >
        {status === "hold" ? "Resume unit" : "Pause unit"}
      </button>
      <Note error={error} ok={null} />
    </div>
  );
}

export function BudgetForm({ ventureId }: { ventureId: string }) {
  const router = useRouter();
  const [kind, setKind] = useState("usd");
  const [cap, setCap] = useState("50");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  return (
    <form
      className="grid gap-2 sm:grid-cols-4"
      onSubmit={async (event) => {
        event.preventDefault();
        setError(null);
        setOk(null);
        try {
          const result = await post(`/ventures/${ventureId}/budget-adjustments`, {
            kind,
            new_cap: cap,
            reason,
          });
          setOk(`Queued for approval (${result.status || "awaiting_approval"}). The cap is unchanged until you approve it.`);
          setReason("");
          router.refresh();
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : "Could not queue the budget change");
        }
      }}
    >
      <label className="text-sm">
        Kind
        <select className="mt-1 block w-full rounded-md border border-line bg-card px-2 py-1" value={kind} onChange={(event) => setKind(event.target.value)}>
          <option value="usd">usd</option>
          <option value="operator_hours">operator hours</option>
          <option value="tokens">tokens</option>
          <option value="cash_cents">cash cents</option>
        </select>
      </label>
      <label className="text-sm">
        New cap
        <input className="mt-1 block w-full rounded-md border border-line bg-card px-2 py-1 font-mono" value={cap} onChange={(event) => setCap(event.target.value)} required />
      </label>
      <label className="text-sm sm:col-span-2">
        Reason
        <input className="mt-1 block w-full rounded-md border border-line bg-card px-2 py-1" value={reason} onChange={(event) => setReason(event.target.value)} required />
      </label>
      <button className="rounded-md bg-pine px-3 py-1.5 text-sm text-paper sm:col-span-4 sm:w-fit" type="submit">
        Queue budget change
      </button>
      <div className="sm:col-span-4">
        <Note error={error} ok={ok} />
      </div>
    </form>
  );
}

export function ProposalButtons({ ventureId, actions }: { ventureId: string; actions: string[] }) {
  const router = useRouter();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  if (!actions.length) return <p className="text-sm text-muted">No scale or kill move is legal from this stage.</p>;
  return (
    <div className="space-y-2">
      <input
        className="w-full rounded-md border border-line bg-card px-3 py-2 text-sm"
        placeholder="Why this move, in one sentence"
        value={reason}
        onChange={(event) => setReason(event.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        {actions.map((action) => (
          <button
            key={action}
            className={action === "kill_venture" ? "rounded-md border border-rust px-3 py-1.5 text-sm text-rust" : "rounded-md bg-pine px-3 py-1.5 text-sm text-paper"}
            type="button"
            onClick={async () => {
              setError(null);
              setOk(null);
              try {
                const result = await post(`/ventures/${ventureId}/proposals`, { action, reason });
                setOk(`Proposal queued (${result.status}). Stage stays put until approval.`);
                router.refresh();
              } catch (caught) {
                setError(caught instanceof Error ? caught.message : "Could not propose");
              }
            }}
          >
            Propose {action === "kill_venture" ? "kill" : "scale"}
          </button>
        ))}
      </div>
      <Note error={error} ok={ok} />
    </div>
  );
}

export function ApprovalActions({ id, actionClass }: { id: string; actionClass: string }) {
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [args, setArgs] = useState("");
  useEffect(() => setReady(true), []);

  async function decide(decision: "approve" | "reject" | "edit") {
    setError(null);
    let parsed: Record<string, unknown> | undefined;
    if (decision === "edit") {
      try {
        parsed = JSON.parse(args) as Record<string, unknown>;
      } catch {
        setError("Edited args must be JSON.");
        return;
      }
    }
    try {
      const response = await fetch(`/api/aipos/approvals/${id}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision, reason: "operator console", args: parsed }),
      });
      const payload = (await response.json().catch(() => ({}))) as { message?: string; status?: string };
      if (!response.ok) {
        setError(payload.message || "Decision failed");
        return;
      }
      setStatus(payload.status || decision);
      router.refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Decision failed");
    }
  }

  return (
    <div className="space-y-2" data-testid={`approval-${actionClass}`}>
      <div className="flex flex-wrap gap-2">
        <button className="rounded-md bg-pine px-3 py-1.5 text-sm text-paper" type="button" disabled={!ready} onClick={() => decide("approve")}>
          Approve
        </button>
        <button className="rounded-md border border-rust px-3 py-1.5 text-sm text-rust" type="button" disabled={!ready} onClick={() => decide("reject")}>
          Reject
        </button>
      </div>
      <label className="block text-xs text-muted">
        Edit args as JSON, then apply the edited call
        <textarea className="mt-1 w-full rounded-md border border-line bg-card p-2 font-mono text-xs" rows={3} value={args} onChange={(event) => setArgs(event.target.value)} />
      </label>
      <button className="rounded-md border border-ink px-3 py-1.5 text-sm" type="button" onClick={() => decide("edit")}>
        Apply edit
      </button>
      {status ? <p className="text-sm text-moss">Recorded: {status}</p> : null}
      {error ? <p className="text-sm text-rust">{error}</p> : null}
    </div>
  );
}

export function CadenceForm({ ventureId, cadence }: { ventureId: string; cadence: string }) {
  const router = useRouter();
  const [value, setValue] = useState(cadence);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={async (event) => {
        event.preventDefault();
        setError(null);
        try {
          await post(`/ventures/${ventureId}/cadence`, { cadence: value });
          router.refresh();
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : "Could not change the loop");
        }
      }}
    >
      <label className="text-sm">
        Loop
        <select
          className="ml-2 rounded-md border border-line bg-card px-2 py-1"
          value={value}
          onChange={(event) => setValue(event.target.value)}
        >
          <option value="off">off</option>
          <option value="daily">daily</option>
          <option value="weekly">weekly</option>
        </select>
      </label>
      <button className="rounded-md border border-ink px-3 py-1.5 text-sm" type="submit">
        Save loop
      </button>
      <Note error={error} ok={null} />
    </form>
  );
}

export function ConfirmDraft({
  ventureId,
  kind,
  criterionId,
}: {
  ventureId: string;
  kind: "goal" | "kill";
  criterionId?: string;
}) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  return (
    <div>
      <button
        className="rounded-md bg-pine px-3 py-1.5 text-sm text-paper"
        type="button"
        onClick={async () => {
          setError(null);
          try {
            const path =
              kind === "goal"
                ? `/ventures/${ventureId}/goal-draft/confirm`
                : `/ventures/${ventureId}/kill-criteria/${criterionId}/confirm`;
            await post(path, {});
            router.refresh();
          } catch (caught) {
            setError(caught instanceof Error ? caught.message : "Could not confirm");
          }
        }}
      >
        Confirm draft
      </button>
      <Note error={error} ok={null} />
    </div>
  );
}

export function RepoForm({ ventureId, repoUrl }: { ventureId: string; repoUrl: string | null }) {
  const router = useRouter();
  const [url, setUrl] = useState(repoUrl || "");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={async (event) => {
        event.preventDefault();
        setError(null);
        setOk(null);
        try {
          await post(`/ventures/${ventureId}/repo`, { url });
          setOk(url.trim() ? "Repo saved." : "Repo cleared.");
          router.refresh();
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : "Could not save the repo");
        }
      }}
    >
      <input
        className="min-w-72 flex-1 rounded-md border border-line bg-card px-3 py-2 text-sm"
        value={url}
        placeholder="https://github.com/owner/repo"
        onChange={(event) => setUrl(event.target.value)}
      />
      <button className="rounded-md bg-pine px-3 py-1.5 text-sm text-paper" type="submit">
        Save repo
      </button>
      <Note error={error} ok={ok} />
    </form>
  );
}

export function AddUnitForm() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  return (
    <form
      className="grid gap-2 sm:grid-cols-2"
      onSubmit={async (event) => {
        event.preventDefault();
        setError(null);
        setOk(null);
        const form = new FormData(event.currentTarget);
        try {
          await post("/registry/ventures", {
            name: String(form.get("name") || ""),
            slug: String(form.get("slug") || ""),
            venture_type: String(form.get("venture_type") || ""),
            thesis: String(form.get("thesis") || ""),
          });
          setOk("Unit added with a $0 cash cap and the loop off.");
          event.currentTarget.reset();
          router.refresh();
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : "Could not add the unit");
        }
      }}
    >
      <input className="rounded-md border border-line bg-card px-3 py-2 text-sm" name="name" placeholder="Name" required />
      <input className="rounded-md border border-line bg-card px-3 py-2 text-sm" name="slug" placeholder="slug" required />
      <select className="rounded-md border border-line bg-card px-3 py-2 text-sm" name="venture_type" defaultValue="saas">
        <option value="consulting">consulting</option>
        <option value="saas">saas</option>
        <option value="education">education</option>
        <option value="marketplace">marketplace</option>
        <option value="property">property</option>
        <option value="trading_experiment">trading_experiment</option>
        <option value="research">research</option>
        <option value="internal_tool">internal_tool</option>
        <option value="other">other</option>
      </select>
      <input className="rounded-md border border-line bg-card px-3 py-2 text-sm" name="thesis" placeholder="Thesis" required />
      <button className="rounded-md bg-pine px-3 py-1.5 text-sm text-paper sm:col-span-2" type="submit">
        Add unit
      </button>
      <div className="sm:col-span-2">
        <Note error={error} ok={ok} />
      </div>
    </form>
  );
}

export function ImportForm() {
  const router = useRouter();
  const [yaml, setYaml] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  return (
    <form
      className="space-y-2"
      onSubmit={async (event) => {
        event.preventDefault();
        setError(null);
        setOk(null);
        try {
          const result = (await post("/registry/import", { yaml })) as {
            status?: string;
            created?: string[];
            updated?: string[];
          };
          setOk(`Imported. Created ${(result.created || []).length}, updated ${(result.updated || []).length}.`);
          router.refresh();
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : "Import failed");
        }
      }}
    >
      <textarea
        className="w-full rounded-md border border-line bg-card p-3 font-mono text-xs"
        rows={8}
        value={yaml}
        placeholder="Paste a ventures registry"
        onChange={(event) => setYaml(event.target.value)}
        required
      />
      <button className="rounded-md bg-pine px-3 py-1.5 text-sm text-paper" type="submit">
        Import
      </button>
      <Note error={error} ok={ok} />
    </form>
  );
}

export function SignOut() {
  const router = useRouter();
  return (
    <button
      className="text-left text-sm text-paper/70"
      type="button"
      onClick={async () => {
        await fetch("/api/session", { method: "DELETE" });
        router.push("/login");
        router.refresh();
      }}
    >
      Sign out
    </button>
  );
}
