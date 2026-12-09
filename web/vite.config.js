import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// The build goes into the Python package, so `pip install` ships the UI without needing Node.
export default defineConfig({
  plugins: [vue()],
  build: { outDir: "../src/samvada/webui", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/ws": { target: "ws://127.0.0.1:8000", ws: true } } },
});
