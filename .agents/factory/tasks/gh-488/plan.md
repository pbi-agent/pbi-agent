# gh-488 — Default web chat to Interactive mode

## Summary and assumptions

plan: ready — build profile, normal risk. Change only the initial web preference when the browser has no saved value. Treat every stored `false` as saved off, including values written automatically by the old UI. No migration.

A new session's first message is its first tool-bearing turn. Keep the empty-session request limited to title/profile. No public API, type, CLI, tool-selection or presentation changes.

## Implementation

- In `SessionPage.tsx`, initialize state with `(window.localStorage.getItem("pbi-agent.interactive-mode") ?? "true") === "true"`. Only a missing key changes behavior. Keep the existing write effect, controls and both message send paths.
- In `docs/tools.md`, replace the opt-in instruction with the fresh-browser default, remembered choice and Shift+Tab opt-out for the next turn. Retain the `ask_user` restrictions. The UI already describes current state and the available action, not a default; preserve its copy.

## acceptance_tests

Use `SessionPage.test.tsx` with mocked API calls. Record each criterion's test or verification and result in `build.md`.

- Fresh storage: assert pressed, “Disable interactive mode” and composer on before any interaction. Verify the empty creation payload omits the flag and first and subsequent messages send `interactive_mode: true`, enabling `ask_user` through the existing runtime. Cover expanded text and slash commands. Remove the enabling shortcut from the default-on continuation test.
- Saved off: seed `"false"` before render, assert unpressed and composer off, and verify first and continuation sends carry `false`. Seed `"true"` separately and confirm on. Toggle off by click and back on by Shift+Tab, checking storage and unmounting/remounting without clearing storage after each change. Keep both tooltip states and ignored shortcut variants covered.
- Compatibility: inspect the final diff and message schema to confirm omitted `interactive_mode` still defaults to `False` and CLI defaults, runtime gating and request contracts are untouched.

## Validation and docs check

- Put cached Bun first on PATH; confirm `bun --version` is `1.4.4`. Run `bun run test:web`, `bun run lint`, `bun run typecheck` and `bun run web:build`. Include the regenerated tracked SPA bundle, including replaced chunks. Review generated and handwritten changes together; reassess risk if over roughly 15 files or 500 changed lines.
- Search README, docs and web UI for contradictory opt-in instructions. Check the revised paragraph against the tested toggle behavior, then run `bun run docs:build`. Record version, commands, outcomes and bundle review in the build report.
