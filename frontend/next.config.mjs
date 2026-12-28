/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  output: process.env.NEXT_PUBLIC_LOCAL_WORKBENCH === "true" ? undefined : "standalone",
  outputFileTracingRoot: process.cwd(),
  // 云端润色最长要等 55 秒，转发默认 30 秒就断开。
  experimental: { proxyTimeout: 60_000 },
  async rewrites() {
    const localBackend = process.env.LEXFLOW_BACKEND_PROXY;
    if (!localBackend) return [];
    if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(localBackend)) throw new Error("Local proxy must use loopback.");
    return [{ source: "/api/:path*", destination: `${localBackend}/:path*` }];
  }
};

export default nextConfig;
