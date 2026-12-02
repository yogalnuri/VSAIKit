import type { NextConfig } from "next";
import path from "node:path";
import { withSerwist } from "@serwist/turbopack";

const nextConfig: NextConfig = {
  turbopack: {
    root: path.resolve(__dirname),
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async headers() {
    return [{ source: "/serwist/sw.js", headers: [{ key: "Service-Worker-Allowed", value: "/" }] }];
  },
};

export default withSerwist(nextConfig);
