import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
  agentRules: false,
  turbopack: { root: import.meta.dirname },
};

export default nextConfig;
