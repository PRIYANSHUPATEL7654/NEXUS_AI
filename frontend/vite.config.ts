import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin } from "vite";

/** Puts the API's origin into the Content-Security-Policy of dist/_headers, so the page may call only its own API. */
function apiOriginInHeaders(apiUrl: string): Plugin {
  let outDir = "dist";
  return {
    name: "nexus-csp-api-origin",
    apply: "build",
    configResolved(config) { outDir = resolve(config.root, config.build.outDir); },
    closeBundle() {
      const file = resolve(outDir, "_headers");
      const origin = new URL(apiUrl).origin;
      writeFileSync(file, readFileSync(file, "utf8").replaceAll("__API_ORIGIN__", origin));
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  return {
    plugins: [react(), apiOriginInHeaders(env.VITE_API_BASE_URL || "http://127.0.0.1:8000")],
    server: {
      host: "0.0.0.0",
      port: 5173,
    },
    preview: {
      host: "0.0.0.0",
      port: 4173,
    },
  };
});
