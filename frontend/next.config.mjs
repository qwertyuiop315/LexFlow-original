/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  output: process.env.NEXT_PUBLIC_LOCAL_WORKBENCH === "true" ? undefined : "standalone",
  outputFileTracingRoot: process.cwd(),
  // 协同审查可串行调用模型三次，每次最多 45 秒，另留本地检索和写回时间。
  experimental: { proxyTimeout: 180_000 },
  async rewrites() {
    const localBackend = process.env.LEXFLOW_BACKEND_PROXY;
    if (!localBackend) return [];
    if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(localBackend)) throw new Error("Local proxy must use loopback.");
    return [{ source: "/api/:path*", destination: `${localBackend}/:path*` }];
  }
};

export default nextConfig;
