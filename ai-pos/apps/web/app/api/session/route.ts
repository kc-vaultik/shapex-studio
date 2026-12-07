import { NextResponse } from "next/server";

import { SESSION_COOKIE, keysMatch, sessionToken } from "@/lib/session";

export async function POST(request: Request) {
  const payload = (await request.json().catch(() => ({}))) as { apiKey?: string };
  const expected = process.env.AIPOS_API_KEY || "";
  if (!keysMatch(payload.apiKey || "", expected)) {
    return NextResponse.json(
      { code: "UNAUTHORIZED", message: "that key does not match this console", details: {} },
      { status: 401 },
    );
  }
  const response = NextResponse.json({ status: "ok" });
  response.cookies.set(SESSION_COOKIE, await sessionToken(expected), {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.AIPOS_ENV === "prod",
    path: "/",
    maxAge: 60 * 60 * 12,
  });
  return response;
}

export async function DELETE() {
  const response = NextResponse.json({ status: "ok" });
  response.cookies.set(SESSION_COOKIE, "", { httpOnly: true, path: "/", maxAge: 0 });
  return response;
}
