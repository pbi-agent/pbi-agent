# pbi-agent.com

The landing page: HTML, CSS and a little TypeScript, built with Vite and served as static assets by the Cloudflare Worker `pbi-agent-site`.

```bash
bun install
bun run dev      # http://127.0.0.1:5180
bun run build    # type check and build to dist/
```

`src/metal.ts` draws the mark on the cover in a shader. The same shape is the `#mark` symbol in `index.html`, so change both together. The version on the page comes from `pyproject.toml` at build time.

The page is about results: what someone asks and what they get back. How things work belongs in the docs, which the page links to. Links to other sites open in a new tab, which `vite.config.ts` adds.

The pictures in `src/shots` are the real app in a sample project. Each file was captured at the width in its name with a matching device scale factor, not resized, so text stays sharp. If the layout width changes, update `sizes` in `index.html` as well: a wrong hint makes browsers stretch a small file.

## Deployment

`.github/workflows/deploy-site.yml` builds every pull request that touches this folder, and deploys from `master`.

It uses the secrets `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` of the GitHub environment `pbi-agent.com`, which only `master` can use. The token has the role **Individual Workers Editor** for `pbi-agent-site` and nothing else. To replace it, create one in the Cloudflare dashboard under **Account API tokens** (scope **Specified Workers**), then run:

```bash
gh secret set CLOUDFLARE_API_TOKEN --repo pbi-agent/pbi-agent --env pbi-agent.com
```

To deploy by hand, sign in with `cf auth login` and run `bun run deploy`. This also attaches the domain, which the token in CI cannot do.

## Domains

| Name | Goes to |
| --- | --- |
| `pbi-agent.com` | The Worker, attached by `cloudflare.config.ts` |
| `www.pbi-agent.com` | Redirect rule in Cloudflare to `pbi-agent.com` |
| `doc.pbi-agent.com` | CNAME to `pbi-agent.github.io` without proxy, so that GitHub can renew its certificate |
