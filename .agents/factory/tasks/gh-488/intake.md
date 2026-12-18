## Summary
On master `3d8a2729`, fresh web chat starts off and sends the first message with Interactive mode disabled. Both saved states persist; the requested change concerns browsers with no stored choice. Issue #488 is open with no comments; `gh` searches for “interactive mode” found no competing open issue or PR.

## Findings
- `webapp/src/components/session/SessionPage.tsx:269-270,629-630` — only the string `true` enables the mode. The effect writes the state on mount as well as on changes. An existing `false` may therefore come from simply visiting the old UI; it cannot be distinguished from an explicit opt-out. Both count as saved off under #488. `git log -S'pbi-agent.interactive-mode'` traces the key to `721fae85`.
- `webapp/src/components/session/SessionPage.tsx:652,1311-1324,1665` — Shift+Tab, toggle, tooltip and composer share the same state. Labels describe current state, not a default. No contrary UI copy found.
- `webapp/src/components/session/SessionPage.tsx:959-965,1000-1003,1028-1062` and `src/pbi_agent/web/api/schemas/system.py:376-378,402-408` — creating an empty session accepts title/profile only. The first and subsequent agent messages carry `interactive_mode` for both expanded text and slash commands. Omission defaults to false. (Inferred) “new sessions” means the first turn of a new session, not adding a field to the empty-session POST, consistent with the explicit API exclusion.
- `src/pbi_agent/web/api/routes/system.py:274,299`, `src/pbi_agent/agent/session/runtime.py:583-590,690-695,871,909`, `src/pbi_agent/agent/session/shared.py:42` — the web flag feeds per-turn tool availability; `ask_user` is interactive-only. No change requested to CLI, tool selection logic or model behavior. `tests/test_session.py:2789` covers interactive prompt rules.
- `webapp/src/components/session/SessionPage.test.tsx:629,1714-1801,2256-2283,2315,4321` — storage is cleared; tooltip and shortcut tests assume fresh off, continuation toggles before expecting true, and slash and expanded sends expect false. No explicit saved-off restore case found. Acceptance needs fresh on and saved off, both saved values surviving reload, toggle persistence and matching first/subsequent message flags.
- `docs/tools.md:18` tells users to turn it on before sending; this implies opt-in. The “no” at `docs/tools.md:42` means non-destructive. `README.md:30`, `docs/model-profiles.md:89` and `docs/customization/commands.md:86` describe the control without asserting a default.
- `package.json:5,18` — Bun 1.4.4, Bun-run Vite. Required build-stage validation: `bun run test:web`, `bun run lint`, `bun run typecheck`, `bun run web:build` with tracked output, and `bun run docs:build`. Only the isolated base build ran at intake.

## Reproduction
Followed verify scratch protocol. SQLite read-only backup with leases cleared in copy only; empty fixture `S=/tmp/gh488.PFrX5y`, workspace `$S/ws`. With cached Bun 1.4.4 first on PATH, `bun run web:build --outDir "$S/app"` passed; `diff -qr "$S/app" src/pbi_agent/web/static/app` printed nothing. Served the identical tracked bundle:

```sh
PBI_AGENT_SESSION_DB_PATH="$S/sessions.db" BROWSER=true nohup uv run --no-sync --directory "$S/ws" --project "$PWD" pbi-agent web --port 7488 --no-open > "$S/web.log" 2>&1 &
echo $! > "$S/web.pid"
curl -fsS http://127.0.0.1:7488/api/bootstrap -o /dev/null -w '%{http_code}\n'
```

HTTP 200. Headless Playwright with cached Chromium shell 1255, `/sessions`: read `aria-pressed` and localStorage `pbi-agent.interactive-mode`. Fresh false/false → click true/true → reload true/true → click false/false → reload false/false. Submitted `test` via Enter; intercepted and aborted the messages POST before provider execution. Empty POST `/api/sessions` omitted the flag; `/api/sessions/{id}/messages` sent false. Repeated in a second clean browser without any toggle interaction: pressed false, first message false (expected true for both under #488). No live model call. Browsers closed, uv PID 38202 stopped, no listener or matching process per lsof/pgrep, scratch removed.

## Unknowns
- None. Pre-existing modified `TODO.md` and task directory do not overlap implementation; master aligned with origin/master.

## Scope estimate
- Surfaces: frontend, docs, tracked static output.
- Likely files or areas: `webapp/src/components/session/SessionPage.tsx`, adjacent `SessionPage.test.tsx`, `docs/tools.md`, `src/pbi_agent/web/static/app/`.
- Size: estimated 6–10 paths, 40–100 handwritten changed lines, likely under 300 total including regenerated chunks.

## Risk and profile
- risk: normal — no triggers expected under `.agents/factory/profiles.md:54-63`; no contract or dependency change. Reassess generated diff size at build.
- profile: keep build — new preference default, not a regression.

## Verdict
intake: proceed — reproduced the current default and identified the existing first-turn contract; no human decision needed.
