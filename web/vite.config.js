// Vite config. In development, /api is proxied to the deployed HTTP API so the
// dashboard runs locally against real data:  VITE_API_TARGET=https://<id>.execute-api... npm run dev
// In production CloudFront serves the app and routes /api/* to the same API.
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    plugins: [react()],
    build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 600 },
    server: env.VITE_API_TARGET
      ? { proxy: { "/api": { target: env.VITE_API_TARGET, changeOrigin: true } } }
      : {},
  };
});
