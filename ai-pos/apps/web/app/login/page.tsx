"use client";

import { useState } from "react";

export default function LoginPage() {
  const [apiKey, setApiKey] = useState("");
  const [error, setError] = useState<string | null>(null);

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6">
      <p className="font-mono text-xs uppercase tracking-[0.2em] text-muted">AI-POS</p>
      <h1 className="mt-2 text-3xl">Operator sign-in</h1>
      <p className="mt-2 text-sm text-muted">One operator. The key stays in an httpOnly cookie after this check.</p>
      <form
        className="mt-6 space-y-3"
        onSubmit={async (event) => {
          event.preventDefault();
          setError(null);
          const response = await fetch("/api/session", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ apiKey }),
          });
          if (!response.ok) {
            const body = (await response.json().catch(() => ({}))) as { message?: string };
            setError(body.message || "Sign-in failed");
            return;
          }
          window.location.assign("/");
        }}
      >
        <label className="block text-sm" htmlFor="api-key">
          API key
          <input
            id="api-key"
            className="mt-1 w-full rounded-md border border-line bg-card px-3 py-2 font-mono"
            type="password"
            autoComplete="current-password"
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            required
          />
        </label>
        <button className="rounded-md bg-pine px-4 py-2 text-sm text-paper" type="submit">
          Enter
        </button>
        {error ? <p className="text-sm text-rust">{error}</p> : null}
      </form>
    </main>
  );
}
