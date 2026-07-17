import type { NextConfig } from "next";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  // Django API routes end in a slash; don't 308-redirect them to slashless.
  skipTrailingSlashRedirect: true,
  async rewrites() {
    // Proxy API calls to the Django backend so the browser never hits CORS.
    // Django routes end in "/", which :path* drops — add it back explicitly.
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*/` }];
  },
};

export default nextConfig;
