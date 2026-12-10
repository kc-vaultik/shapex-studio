import { NextRequest, NextResponse } from "next/server";

const base = () => process.env.AIPOS_API_URL || "http://127.0.0.1:8000";

async function proxy(request: NextRequest, path: string[]) {
  const target = `${base()}/${path.join("/")}${request.nextUrl.search}`;
  const method = request.method;
  const response = await fetch(target, {
    method,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      "X-API-Key": process.env.AIPOS_API_KEY || "",
    },
    body: method === "GET" || method === "HEAD" ? undefined : await request.text(),
  });
  const text = await response.text();
  return new NextResponse(text, {
    status: response.status,
    headers: { "Content-Type": response.headers.get("Content-Type") || "application/json" },
  });
}

type Context = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return proxy(request, path);
}

export async function POST(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return proxy(request, path);
}
