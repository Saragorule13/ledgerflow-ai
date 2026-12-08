import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Lets a verification build run without touching a running dev server's .next.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  experimental: {
    // Invoice extraction (SIE vision + HSN rerank + reply) can take longer than
    // the 30s default, which would surface as a proxy error mid-demo.
    proxyTimeout: 180_000,
  },
  async rewrites() {
    return [
      {
        source: "/backend/:path*",
        // Read at build time. Set BACKEND_URL (e.g. the Railway domain) before `next build`.
        destination: `${(process.env.BACKEND_URL || "http://127.0.0.1:8000").replace(/\/+$/, "")}/:path*`,
      },
    ];
  },
};

export default nextConfig;
