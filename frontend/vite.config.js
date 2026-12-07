import { defineConfig } from "vite";
import { copyFile, cp } from "node:fs/promises";

const backend = "http://127.0.0.1:8765";
export default defineConfig({
  esbuild: { jsx: "automatic" },
  publicDir: false,
  plugins: [{
    name: "install-python-static-assets",
    async writeBundle() {
      await cp(new URL("./dist/react-build/", import.meta.url), new URL("../backend/web_app/react-build/", import.meta.url), {recursive: true});
      await copyFile(new URL("./dist/index.html", import.meta.url), new URL("../backend/web_app/index.html", import.meta.url));
    },
  }],
  server: {
    proxy: Object.fromEntries(
      ["/api", "/assets", "/audio"].map((path) => [path, backend]),
    ),
  },
  build: {
    assetsDir: "react-build",
    cssMinify: false,
    modulePreload: { polyfill: false },
    rollupOptions: {
      output: {
        entryFileNames: "react-build/signa.js",
        assetFileNames: "react-build/[name][extname]",
      },
    },
  },
});
