# Verify: gh-470

verify: pass

Run by the conductor on the working tree after reviewer round 2 and code-quality round 2 were clean (fix-1 and fix-2 applied).

## Validation
```text
HOME=<scratch> uv run pytest -q      -> ran to 100%, no failures or errors reported (tail shows only pass/skip marks; the count line was not captured)
uv run ruff check .                  -> All checks passed!
uv run ruff format --check .         -> 626 files already formatted
uv run basedpyright                  -> 0 errors, 0 warnings, 0 notes
bun run test:web                     -> 62 files, 934 tests passed (run after fix-2, source unchanged since)
bun run lint                         -> clean
bun run typecheck                    -> clean
bun run docs:build                   -> build complete
bunx bun@1.4.4 run web:build         -> git status identical before and after (bundle: no drift)
git diff --check                     -> clean
```

Scope: 9 tracked hand-written files changed (+461/-16) plus 3 new (`webapp/src/lib/pasteSnippets.ts`, its test, `webapp/src/components/session/PasteSnippetCard.tsx`) and the rebuilt bundle. `git status --short src/pbi_agent | grep -v static/app` is empty: no backend edit.

## Live check (verify skill, scratch server, full check because fix-1 and fix-2 changed source)
- Scratch dir `<scratchpad>/verify`: consistent copy of `~/.pbi-agent/sessions.db` with the lease cleared in the copy; fixture session `fixture470` (user message `Why does this fail?` plus two `<pasted_text>` blocks, one assistant reply); workspace `verify/ws`. The build-stage fixtures were gone (scratchpad cleared by a session restart), so the conductor rebuilt them.
- Server: port 7437, `PBI_AGENT_SESSION_DB_PATH` set to the copy; served `index-BdtPpHaD.js`, the same file `index.html` in the tree references. Stopped by PID afterwards; `fuser 7437/tcp` exit 1, `pgrep` prints nothing.
- Driver: `<scratchpad>/verify-scripts/live_paste.py` (Playwright, cached headless Chromium 1255, real `Control+V` / `Control+Shift+V` key presses on the system clipboard; the message POST is captured and aborted, so no tokens were spent). Raw result: `<scratchpad>/verify/live-result.json`.
- Only Chromium on Linux was checked. `Cmd+Shift+V` and Safari were not; the docs say so.

## Acceptance criteria
| AC | Result | Evidence |
| --- | --- | --- |
| 1 | pass | Live: Ctrl+V of 223 characters gave 1 card in the "Pasted snippets" row, textarea value empty; card row bottom 836 < input top 850. Vitest AC1 case. |
| 2 | pass | Live: Ctrl+V of exactly 100 characters put 100 characters in the textarea, 0 cards. Vitest boundary tests at 100/101. |
| 3 | pass | Live: Ctrl+Shift+V of 500 characters put 500 characters inline with no new card; the next plain Ctrl+V (150 characters) made a card. Vitest covers `ctrlKey`, `metaKey` and `code: "KeyV"` with a Cyrillic `key`. |
| 4 | pass | Live: card text `Pasted text / 223 characters · 3 lines / first line of log`; the dialog text equals the pasted text exactly; remove took 3 cards to 2 and focus returned to the textarea. |
| 5 | pass | Live: captured `POST .../messages` text starts with `Explain these\n\n<pasted_text index="1">` and holds both blocks with exact content. Timeline fixture shows 2 read-only cards, no remove buttons, no raw `<pasted_text` in the page text. |
| 6 | pass | Live: with `localStorage` `pbi-agent.paste-snippet-limit` = 10, a 20-character paste made a card. Vitest: default 100, invalid values fall back, Settings > Appearance field stores 250. Docs: `docs/session-commands.md:222` and `docs/web-ui.md:89` state the default of 100 and `0` = off. |
| 7 | pass | Live: two snippets present at send, sent as `index="1"` and `index="2"` (block count 2). Vitest: 3 pastes, remove the middle one, order kept. |

Layout: `documentElement` clientWidth/scrollWidth 1280/1280 and 390/390 (no horizontal page scroll).

## Known limits (unchanged from plan-2 and build.md)
- ArrowUp history, the queued follow-up row and restored input show the raw `<pasted_text>` text, as reply snippets do.
- A snippet-only message gets a session title starting with the tag (title is built on the server; out of scope by the no-backend decision).
- The limit is per browser.
