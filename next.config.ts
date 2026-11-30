import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  reactCompiler: true,
  experimental: {
    staticGenerationMaxConcurrency: 2,
  },
  async redirects() {
    return [
      {
        source: "/issues",
        destination: "/tasks",
        permanent: true,
      },
      {
        source: "/issues/:path*",
        destination: "/tasks/:path*",
        permanent: true,
      },
    ];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
