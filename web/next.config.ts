import type { NextConfig } from "next";

// The browser only ever talks to this origin. /api is passed on to FastAPI, so the
// session cookie stays first-party and no CORS rules are needed.
const api = process.env.API_URL ?? "http://localhost:8000";

const config: NextConfig = {
  output: "standalone",
  compress: false, // compression would hold back the event stream
  poweredByHeader: false,
  rewrites: async () => [{ source: "/api/:path*", destination: `${api}/api/:path*` }],
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
      ],
    },
  ],
};
export default config;
