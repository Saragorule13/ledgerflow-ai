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
        // Keep the deployed demo usable even if the hosting provider's build
        // environment is missing BACKEND_URL. Local .env.local still overrides
        // this default when running the dashboard locally.
        destination: `${(process.env.BACKEND_URL || "https://ledgerflow-ai-production.up.railway.app").replace(/\/+$/, "")}/:path*`,
      },
    ];
  },
};

export default nextConfig;
