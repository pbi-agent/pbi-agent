---
id: gh-460
type: build
type_reason: Tooling/dependency addition (new lint tool), no behavior fix
source: https://github.com/pbi-agent/pbi-agent/issues/460
risk: high
risk_triggers: dependencies (package.json, bun.lock); likely CI workflow (.github/workflows/)
stage: intake
status: rejected
---
# Add shadcn lint

## Goal

Set up `@shadcn/lint` in this project following https://github.com/shadcn-ui/lint/blob/main/SETUP.md, so shadcn/ui usage in `webapp/` is linted.

## Acceptance criteria

1. `@shadcn/lint` is installed as a dev dependency and configured per its SETUP.md for the `webapp/` shadcn setup (`webapp/components.json`).
2. A documented command runs shadcn lint (wired into `bun run lint` or a dedicated script) and passes on the current tree, with any genuine findings fixed or explicitly configured.
3. CI runs the shadcn lint check (either via the existing lint step or a new step).
4. Existing checks stay green: `bun run lint`, `bun run typecheck`, `bun run test:web`, `bun run web:build` (no static bundle drift unless sources change).
5. Contributor docs (AGENTS.md common commands and/or docs) mention the command if a new one is added.

## Links

- Issue: https://github.com/pbi-agent/pbi-agent/issues/460
- Setup guide: https://github.com/shadcn-ui/lint/blob/main/SETUP.md

## Environment notes

- Working tree clean on `master`, in sync with `origin/master` (no unpushed base commits).

## Stage files

- intake: intake.md

## Gate log

| stage | gate | decision | note |
| --- | --- | --- | --- |
| intake | auto | rejected | Already set up by 8728550d; human confirmed stop, close issue, skip learn |

## Stage log

| stage | round | result | note |
| --- | --- | --- | --- |
| intake | 1 | reject | @shadcn/lint 0.2.5 already in package.json, eslint.config.mjs, CI lint; 0 findings |
