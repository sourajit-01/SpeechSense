import type { NextConfig } from "next";

const config: NextConfig = {
  output: process.env.SPEECH_STANDALONE === "1" ? "standalone" : undefined,
  poweredByHeader: false,
  devIndicators: false,
  experimental: { cpus: 2 },
  async rewrites() {
    const local = process.env.SPEECH_INTERNAL_API ?? "http://127.0.0.1:8000";
    if (process.env.VERCEL === "1") {
      return [
        { source: "/api/:route((?!index$).+)", destination: "/api/index?__speech_route=:route" },
      ];
    }
    return [{ source: "/api/:path*", destination: local + "/api/:path*" }];
  },
};
export default config;
