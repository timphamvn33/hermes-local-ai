import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: the UI talks to the FastAPI backend through this proxy (same origin, no CORS).
export default defineConfig({
  plugins: [react()],
  clearScreen: false,
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: "http://127.0.0.1:8765", changeOrigin: true },
    },
  },
  build: { outDir: "dist", target: "es2022" },
});
