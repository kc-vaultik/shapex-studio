import { AddUnitForm, ImportForm } from "@/components/actions";

export const dynamic = "force-dynamic";

export default function RegistryPage() {
  return (
    <main className="space-y-8">
      <header>
        <p className="font-mono text-xs uppercase tracking-[0.16em] text-muted">Registry</p>
        <h1 className="text-3xl">Ventures</h1>
        <p className="mt-2 max-w-2xl text-sm text-muted">
          A new unit starts on hold, with the loop off and an explicit $0 monthly cash cap. Any spend waits for an
          approved cap change. Turn the daily loop on from the unit page when it should run.
        </p>
      </header>
      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Add a unit</h2>
        <div className="mt-3">
          <AddUnitForm />
        </div>
      </section>
      <section className="rounded-xl border border-line bg-card p-5">
        <h2 className="text-lg">Import YAML</h2>
        <p className="mt-2 text-sm text-muted">
          Re-import updates names, theses, and connector wiring. It does not overwrite a cash cap that was already set.
        </p>
        <div className="mt-3">
          <ImportForm />
        </div>
      </section>
    </main>
  );
}
