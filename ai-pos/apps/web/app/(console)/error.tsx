"use client";

export default function ConsoleError({ error }: { error: Error }) {
  return (
    <main>
      <h1 className="text-2xl">The console could not read the API</h1>
      <p className="mt-2 text-sm text-rust">{error.message}</p>
    </main>
  );
}
