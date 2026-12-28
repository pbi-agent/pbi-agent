import { mergeConfig } from "vite";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import appConfig from "../../../webapp/vite.config";

const here = fileURLToPath(new URL(".", import.meta.url));

// Prototype only, kept out of the shipped bundle.
export default mergeConfig(appConfig, {
  root: here,
  base: "./",
  build: {
    outDir: resolve(here, "../../../node_modules/.cache/todo-progress"),
    target: "esnext",
    assetsInlineLimit: 10_000_000,
  },
});
