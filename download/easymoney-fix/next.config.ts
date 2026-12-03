import type { NextConfig } from "next";

// Trading engine (FastAPI mini service) URL. Behind the sandbox gateway the
// browser talks to the engine directly via ?XTransformPort=3010 and these
// rewrites are never used; they make direct access to this Next server
// (local dev on :3000, or any deployment without the gateway) work by
// proxying /api/* and the /ws upgrade to the engine.
const ENGINE_URL = process.env.EMP_ENGINE_URL || "http://localhost:3010";

const nextConfig: NextConfig = {
  output: "standalone",
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${ENGINE_URL}/api/:path*` },
      { source: "/ws", destination: `${ENGINE_URL}/ws` },
    ];
  },
  // P1: tsc --noEmit is clean (enforced in CI) — type errors fail builds again.
  typescript: {
    ignoreBuildErrors: false,
  },
  reactStrictMode: false,
};

export default nextConfig;
