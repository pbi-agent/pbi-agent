import { defineConfig } from "cf/config";

export default defineConfig({
  worker: {
    name: "pbi-agent-site",
    compatibilityDate: "2026-12-30",
    assets: { notFoundHandling: "404-page" },
    // The token in CI can only ship versions of this Worker. The domain stays
    // attached between deployments, so only a maintainer's `bun run deploy` sets it.
    domains: process.env.CI ? undefined : ["pbi-agent.com"],
    workersDev: false,
    previewUrls: false,
  },
});
