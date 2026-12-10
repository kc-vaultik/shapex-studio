import { NextResponse, type NextRequest } from "next/server";

import { SESSION_COOKIE, sessionToken } from "./lib/session";

export async function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  if (pathname === "/login" || pathname.startsWith("/api/session")) {
    return NextResponse.next();
  }
  const expected = await sessionToken(process.env.AIPOS_API_KEY || "");
  const presented = request.cookies.get(SESSION_COOKIE)?.value;
  if (!presented || presented !== expected) {
    if (pathname.startsWith("/api/")) {
      return NextResponse.json(
        { code: "UNAUTHORIZED", message: "sign in required", details: {} },
        { status: 401 },
      );
    }
    const login = request.nextUrl.clone();
    login.pathname = "/login";
    return NextResponse.redirect(login);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
