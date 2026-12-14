import { NextResponse, type NextRequest } from "next/server";

/**
 * Adds the backend API key to requests going through the `/backend` proxy and
 * optional HTTP Basic auth for the dashboard. The backend key never reaches the
 * browser. Locally, both settings may be unset.
 */
export function middleware(request: NextRequest) {
  const password = process.env.DASHBOARD_PASSWORD;
  const pathname = request.nextUrl.pathname;
  const publicPath =
    pathname === "/welcome" ||
    pathname.startsWith("/_next/") ||
    pathname === "/favicon.ico";

  if (password && !publicPath) {
    const username = process.env.DASHBOARD_USERNAME || "operator";
    const expected = `Basic ${Buffer.from(`${username}:${password}`).toString("base64")}`;
    if (request.headers.get("authorization") !== expected) {
      return new NextResponse("Authentication required", {
        status: 401,
        headers: { "WWW-Authenticate": 'Basic realm="LedgerFlow"' },
      });
    }
  }

  if (pathname.startsWith("/backend")) {
    const apiKey = process.env.BACKEND_API_KEY;
    if (apiKey) {
      const headers = new Headers(request.headers);
      headers.set("x-api-key", apiKey);
      return NextResponse.next({ request: { headers } });
    }
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image).*)"],
  runtime: "nodejs",
};
