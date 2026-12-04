// Vite config. In development, /api is proxied to the deployed HTTP API so the
// dashboard runs locally against real data (`py tasks.py web-dev` sets VITE_API_TARGET).
// In production Vercel serves the app and rewrites /api/* to the same API (vercel.json).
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
