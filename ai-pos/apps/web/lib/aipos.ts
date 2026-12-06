const base = () => process.env.AIPOS_API_URL || "http://127.0.0.1:8000";

export async function aipos<T>(path: string): Promise<T> {
  const response = await fetch(`${base()}${path}`, {
    cache: "no-store",
    headers: {
      Accept: "application/json",
      "X-API-Key": process.env.AIPOS_API_KEY || "",
    },
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { message?: string };
    throw new Error(body.message || `API ${response.status}`);
  }
  return (await response.json()) as T;
}
