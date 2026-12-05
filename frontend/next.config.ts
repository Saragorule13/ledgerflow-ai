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
        destination: "http://127.0.0.1:8000/:path*",
      },
    ];
  },
};

export default nextConfig;
