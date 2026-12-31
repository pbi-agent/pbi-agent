import { readFileSync } from "node:fs";
import { defineConfig } from "vite";

const pyproject = readFileSync(new URL("../pyproject.toml", import.meta.url), "utf8");
const version = /^version = "(.+)"$/m.exec(pyproject)?.[1];
if (!version) throw new Error("No version found in pyproject.toml");
const commit = process.env.GITHUB_SHA ?? "local";

export default defineConfig({
  server: { host: "127.0.0.1", port: 5180 },
  preview: { host: "127.0.0.1", port: 5181 },
  build: {
    assetsInlineLimit: 0,
    rolldownOptions: { input: { index: "index.html", notFound: "404.html" } },
  },
  plugins: [
    {
      name: "version-commit-and-links",
      transformIndexHtml: (html) =>
        html
          .replaceAll("%VERSION%", version)
          .replaceAll("%COMMIT%", commit)
          // Links to other sites open in a new tab.
          .replaceAll('<a href="https://', '<a target="_blank" rel="noopener" href="https://'),
    },
  ],
});
