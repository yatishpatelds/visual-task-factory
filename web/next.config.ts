import type { NextConfig } from "next";

// In production Caddy sends /api/* straight to FastAPI; this rewrite covers
// local development and direct access to the Next.js server.
const api = process.env.API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
};

export default nextConfig;
