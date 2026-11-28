import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The panel is served by FastAPI under /panel (backend/routers/panel.py).
// `npm run dev` proxies the API and images to a backend on port 8000.
export default defineConfig({
  base: "/panel/",
  plugins: [react()],
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: false,
    // One file per route group keeps the first load small.
    chunkSizeWarningLimit: 900,
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/media": "http://127.0.0.1:8000",
      "/article.html": "http://127.0.0.1:8000",
    },
  },
});
