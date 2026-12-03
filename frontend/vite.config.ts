import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API is reached through /api, /health, /openapi.json, /docs, /metrics. In Compose nginx proxies
// these to the backend; locally the dev and preview servers proxy them to 127.0.0.1:8006.
const api = Object.fromEntries(
  ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map((path) => [path, "http://127.0.0.1:8006"]),
);

export default defineConfig({
  plugins: [react()],
  server: { proxy: api },
  preview: { host: "127.0.0.1", port: 5206, strictPort: true, proxy: api },
});
