import { mergeConfig } from "vite";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import appConfig from "../vite.config";

const benchDir = fileURLToPath(new URL(".", import.meta.url));

// Production build, kept out of the shipped bundle.
export default mergeConfig(appConfig, {
  root: benchDir,
  build: { outDir: resolve(benchDir, "../../node_modules/.cache/web-bench"), target: "esnext" },
  preview: { host: "127.0.0.1", port: 7481, strictPort: true },
});
