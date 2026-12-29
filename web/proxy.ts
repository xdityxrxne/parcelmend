import { type NextRequest, NextResponse } from "next/server";

const api = process.env.API_URL ?? "http://localhost:8000";
const secret = process.env.PROXY_SECRET ?? "";
// The header in which the host puts the visitor's real address, and which visitors can't forge.
// Vercel: x-vercel-forwarded-for. Leave empty when nothing trustworthy sets one.
const addressHeader = process.env.CLIENT_IP_HEADER ?? "";

/** Passes /api calls to the API. The browser sees one origin, so the cookie stays first-party. */
export function proxy(request: NextRequest) {
  const headers = new Headers(request.headers);
  // Always overwritten, so whatever a visitor sends in these is ignored
  headers.set("x-parcelmend-proxy", secret);
  headers.set("x-parcelmend-ip", (addressHeader && request.headers.get(addressHeader)) || "unknown");
  const { pathname, search } = request.nextUrl;
  return NextResponse.rewrite(new URL(pathname + search, api), { request: { headers } });
}

export const config = { matcher: "/api/:path*" };
