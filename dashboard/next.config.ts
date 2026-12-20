import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "export",
  agentRules: false,
  turbopack: { root: import.meta.dirname },
};

export default nextConfig;
