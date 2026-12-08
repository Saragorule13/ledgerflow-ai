import { NextResponse, type NextRequest } from "next/server";

/**
 * Adds the backend API key to requests going through the `/backend` proxy.
 *
 * The key is read from BACKEND_API_KEY on the Next.js server and never
 * reaches the browser. Locally (APP_ENV=local backend) it can stay unset.
 */
export function middleware(request: NextRequest) {
  const apiKey = process.env.BACKEND_API_KEY;
  if (!apiKey) {
    return NextResponse.next();
  }
  const headers = new Headers(request.headers);
  headers.set("x-api-key", apiKey);
  return NextResponse.next({ request: { headers } });
}

export const config = {
  matcher: "/backend/:path*",
  runtime: "nodejs",
};
