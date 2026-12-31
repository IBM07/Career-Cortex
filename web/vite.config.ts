import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const at = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const API = "http://127.0.0.1:5000";

// Modes: app (local app), sample (local app on sample data, dev only), site (public page).
export default defineConfig(({ mode, command }) => {
  const site = mode === "site";
  return {
    root: at(site ? "./src/site" : "./src/app"),
    // Flask serves the built app from /static/app/. The site uses relative URLs so any host works.
    base: site ? "./" : command === "build" ? "/static/app/" : "/",
    plugins: [react()],
    define: { __SAMPLE__: JSON.stringify(mode === "sample") },
    build: {
      outDir: at(site ? "./dist/site" : "../static/app"),
      emptyOutDir: true,
      chunkSizeWarningLimit: 600,
    },
    server: {
      port: site ? 5180 : mode === "sample" ? 5174 : 5173,
      strictPort: true,
      fs: { allow: [at("..")] }, // skill_aliases.json is shared with the Python side
      proxy: site ? undefined : { "/jobs": API, "/resume": API, "/health": API, "/filters": API, "/search": API },
    },
  };
});
