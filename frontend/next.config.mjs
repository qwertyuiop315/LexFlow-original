/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  output: process.env.NEXT_PUBLIC_LOCAL_WORKBENCH === "true" ? undefined : "standalone",
  outputFileTracingRoot: process.cwd(),
  async rewrites() {
    const localBackend = process.env.LEXFLOW_BACKEND_PROXY;
    if (!localBackend) return [];
    if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(localBackend)) throw new Error("Local proxy must use loopback.");
    return [{ source: "/api/:path*", destination: `${localBackend}/:path*` }];
  }
};

export default nextConfig;
