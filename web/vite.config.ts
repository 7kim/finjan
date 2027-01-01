import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const path = (to: string) => fileURLToPath(new URL(to, import.meta.url));
const HUB = "http://127.0.0.1:8000";

export default defineConfig(({ command }) => ({
  base: "/next/",
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path("./src"),
      // The built app loads the catalog the hub serves, so a changed word needs no new build.
      "@i18n": command === "build" ? "/i18n" : path("../src/finjan/api/i18n"),
    },
  },
  build: {
    outDir: path("../src/finjan/api/phone_app"),
    emptyOutDir: true,
    license: { fileName: "licenses.md" },
    rolldownOptions: {
      external: /^\/i18n\//,
      // Plain names: the hub has the browser check each file, and a rebuild changes no names.
      output: { entryFileNames: "assets/app.js", assetFileNames: "assets/[name][extname]" },
    },
  },
  server: { proxy: { "/api": HUB, "/app": HUB }, fs: { allow: [path("..")] } },
  test: { environment: "jsdom", include: ["tests/*.test.{ts,tsx}"] },
}));
