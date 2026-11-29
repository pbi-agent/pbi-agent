# gh-460 intake: Add shadcn lint

## Summary
`@shadcn/lint` is already installed, registered in the existing root ESLint flat config with six design-system rules enabled, run by `bun run lint`, and run in CI (`tests.yml` and `release.yml`). All of this landed on `master` in commit `8728550d` ("refactor-ui", 2026-11-07), 16 days before issue #460 was opened (2026-11-23). The current tree lints clean: 0 errors, 0 warnings. A probe confirms the rules fire and pick up the `components.json` theme and component variants. Every acceptance criterion is already met, so the task duplicates work that has already shipped.

## Findings
- `package.json:47` — `@shadcn/lint: ^0.2.5` is already in root `devDependencies`. `bun.lock:34,579` pins `@shadcn/lint@0.2.5`, which matches the npm latest (`bun pm view @shadcn/lint`: latest 0.2.5, published 2026-11-02, peers `eslint>=9.30`, `@typescript-eslint/parser>=8.40`). The repo has `eslint ^9.39.1` and `typescript-eslint ^8.46.2`. `node_modules/@shadcn/lint` 0.2.5 is installed locally. AC1 is met.
- `eslint.config.mjs:2,55` — the plugin is imported as `{ plugin as shadcn }` and registered under `plugins` in the `webapp/src/**/*.{ts,tsx}` block. This is the ESLint registration SETUP.md prescribes. The repo has ESLint only (no Oxlint), so this is the correct linter to use.
- `eslint.config.mjs:15-31,61-73` — six rules are already enabled: `no-raw-colors`, `no-arbitrary-values`, `no-inline-styles`, `no-unknown-classes`, `require-static-classes`, `no-restyle {allow:["layout"]}`. They apply to `webapp/src/**/*.tsx` and exclude `components/ui/**` and `*.test.tsx`. SETUP.md says "do not enable new rules", but the repo owner has already chosen these rules, and SETUP.md says to preserve existing rules.
- `eslint.config.mjs:15-20` (inferred cleanup, not required) — `shadcnStrictFiles` includes `webapp/src/**/*.tsx`. That makes the "warn" block at lines 63-68 fully overridden to "error", so the listed subdirectory globs and the "warn until migrated" comment are stale. This is cosmetic only.
- `package.json:10` — `"lint": "eslint webapp/src webapp/vite.config.ts"` already runs the shadcn rules, which satisfies AC2. AC5 applies only if a new command is added. None is needed, and AGENTS.md already lists `bun run lint`.
- `.github/workflows/tests.yml:54-55` (`bun run lint`, Bun pinned to `1.4.4` at `:28`) and `.github/workflows/release.yml:131-133` — CI already runs the shadcn check. AC3 is met.
- `webapp/package.json` — a stale nested manifest with `packageManager: bun@1.3.11` and a `cn ^0.5.2` dependency (added in `8728550d`), plus `webapp/bun.lock`. No source imports `cn` directly (`rg 'from "cn"' webapp/src` returns nothing). `.agents/memory/tooling.md:12` notes that `shadcn add` may emit `import { cn } from "cn"`. This is possible leftover cleanup, out of scope for #460.
- `webapp/components.json` — `radix-nova`, Tailwind v4 CSS at `src/styles/index.css`, `@/` aliases. Discovery works without extra `settings`: the probe's messages cite `webapp/src/styles/index.css`, theme token `bg-trace-error`, and the Button sizes and variants from `webapp/src/components/ui/button.tsx`.

## Reproduction
Current tree (ESLint JSON output, counted by rule):
```text
$ bun run lint -f json -o <scratch>/lint.json   -> exit=0
total messages: 0   files with messages: 0
```
The probe ran via stdin, so no file was written and the tree is unchanged:
```text
$ printf '...<Button className="p-4 bg-red-500 w-[13px]" style={{color:"red"}}>...' \
  | bunx eslint --stdin --stdin-filename webapp/src/components/settings/AgentsSettingsSection.tsx
  error  "bg-red-500" uses the raw Tailwind palette. Nearest theme tokens: bg-trace-error ...  shadcn/no-raw-colors
  error  "w-[13px]" hardcodes an off-token value. Use "w-3.25" instead                          shadcn/no-arbitrary-values
  error  "p-4" is not allowed on <Button>: <Button> owns its spacing. Use a size (default, xs, sm, lg, icon, ...)  shadcn/no-restyle
  error  "bg-red-500" is not allowed on <Button>: <Button> owns its color. Use a variant: ...  shadcn/no-restyle
  error  Inline style sets color. ...                                                          shadcn/no-inline-styles
✖ 5 problems (5 errors, 0 warnings)
```
History:
```text
$ git log --oneline -S'@shadcn/lint' -- package.json bun.lock
8728550d refactor-ui            (2026-11-07, on master)
$ gh issue view 460 --json createdAt,state
createdAt 2026-11-23T22:08:25Z, state OPEN, body = the SETUP.md quickstart prompt only
```
Local Bun is 1.4.5 and CI pins 1.4.4. No build was run, so bundle drift does not apply.

## Unknowns
- Whether the issue author knew that `8728550d` had already done this setup. The issue body is just the README quickstart prompt, so it was likely filed as a reminder before or alongside that work. The issue can be closed with a reference to `8728550d` (needs human to close).
- Optional follow-ups that #460 does not ask for: collapse the redundant warn/strict blocks in `eslint.config.mjs`, and decide whether `webapp/package.json` and `webapp/bun.lock` (the `cn` dependency and `bun@1.3.11` pin) should be removed. Each would be a separate small chore if wanted.

## Scope estimate
- Surfaces: none required (an optional chore would touch frontend tooling config only).
- Likely files or areas: `eslint.config.mjs`, `webapp/package.json`, `webapp/bun.lock` (optional cleanup only).
- Size: 0 files for #460 as written. The optional cleanup is about 2-3 files and fewer than 20 lines.

## Risk and profile
- risk: high — kept as set in task.md (dependency and CI triggers). In practice no dependency or CI change is needed.
- profile: keep (build) — no reclassification needed, because no work remains.

## Verdict
intake: reject — `@shadcn/lint` was already installed, configured with rules, wired into `bun run lint`, and run in CI by `8728550d` on master (2026-11-07). The tree lints clean (0 findings) and the rules verifiably fire, so every acceptance criterion is already met.
