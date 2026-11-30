build: checks-pass

# Build: gh-470 — long pastes become composer snippets (frontend only)

Implements `plan-2.md` in full, as one group. There is no backend edit: nothing under `src/pbi_agent/` changed except the rebuilt bundle `src/pbi_agent/web/static/app/**`. `api.ts`, `types.ts`, `api-types.generated.ts` and the Python tests are untouched.

## Changed files
New:
- `webapp/src/lib/pasteSnippets.ts`: the `PasteSnippet` type. The limit (`localStorage` key `pbi-agent.paste-snippet-limit`, default 100, `0` turns it off, missing or invalid values fall back to 100, all storage access in try/catch). `shouldConvertPaste`. `serializePasteMessage` and `parsePasteMessage` (`<pasted_text index="n">` blocks after the typed text; content is sent verbatim, and only a literal `</pasted_text` is escaped as `&lt;/pasted_text`). `describePasteSnippet` (preview = first non-empty line cut to 80 characters, plus character and line counts). `formatPasteSnippetSize` ("1,234 characters · 12 lines").
- `webapp/src/lib/pasteSnippets.test.ts`: unit tests for the module.
- `webapp/src/components/session/PasteSnippetCard.tsx`: the card. Its body is a "View pasted text" button showing the preview and size, which opens a shadcn `Dialog` titled "Pasted text" with the size as description and the full text in a scrollable `<pre>`. A "Remove pasted text" X button appears only when `onRemove` is passed.

Edited:
- `webapp/src/components/session/Composer.tsx`:
  - Added `pasteSnippets` state, cleared in `clearComposerDraft`.
  - The paste handler converts text pastes over the limit. A paste stays inline when shell mode is on, or when it comes within 1000 ms of a Ctrl/Cmd+Shift+V keydown (timestamp kept in a ref and cleared on the next text paste).
  - Added a "Pasted snippets" card row (`role="group"`) before `data-composer-input-row`.
  - Snippet-only send and queued follow-up are allowed. The send button and follow-up draft checks account for snippets. A `!` command with snippets is rejected with "Shell commands cannot include pasted snippets."
  - Both send paths send `serializePasteMessage(pasteSnippets, serializeReplyMessage(replySnippets, trimmed))`.
  - Removing a card returns focus to the textarea.
- `webapp/src/components/session/TimelineEntry.tsx`: `UserMessageContent` strips the paste blocks first, then the reply blocks. It renders read-only `PasteSnippetCard`s in the existing card grid, after the reply cards.
- `webapp/src/components/settings/AppearanceSettingsSection.tsx`: a second panel, "Chat input", in the Appearance tab with one number `Field` called "Paste snippet limit" (min 0, step 1). It uses the description text from the plan. Whole numbers are saved on change; other values are not saved.
- `webapp/src/components/session/Composer.test.tsx`, `TimelineEntry.test.tsx`, `webapp/src/components/settings/SettingsPage.test.tsx`: new tests (see the table below).
- `docs/session-commands.md`: two quick-reference rows and a new section, "Pasted text snippets", after "Image uploads from the composer". It covers the limit and its default of 100, the card, viewing and removing, multiple snippets, the tag format (`text` fence), the bypass shortcut and its limits, shell mode, unmount loss, and that the setting lives in Settings > Appearance and is stored per browser.
- `docs/web-ui.md`: one Settings bullet (default 100, `0` turns it off, stored in `localStorage` and not under `~/.pbi-agent/`) that links to the new section.

Generated:
- `src/pbi_agent/web/static/app/index.html` and `assets/*`, rebuilt with `bunx bun@1.4.4 run web:build`. It adds the chunk `pasteSnippets-*.js`, and the hashes of `BoardPage`, `DashboardPage`, `RunDetailModal`, `SessionPage`, `SettingsPage`, `index` js/css changed. `useLocalSttStatus-*.js` is no longer emitted as a separate chunk, because Rolldown regrouped the chunks.

Hand-written diff: 11 files. Edited files: +438/−12. New files: 303 lines (104 lib + 130 test + 69 card).

## Acceptance criteria → tests
| AC | Proof |
| --- | --- |
| 1 | `Composer.test.tsx` › `Composer paste snippets` › "turns a paste over 100 characters into a snippet card above the input (AC1)": the paste is cancelled, the textarea keeps "typed", there is 1 card inside the "Pasted snippets" group, and the group comes before `[data-composer-input-row]` in the DOM. Live: a real Ctrl+V of 300 characters left the textarea at "typed" with 1 card; card bottom y=836 < input row top y=844. |
| 2 | "leaves a paste of 100 characters or less to the browser (AC2)": not cancelled, no card, no group. `pasteSnippets.test.ts` › "keeps exactly the limit inline and converts one character more". Live: a 100-character Ctrl+V went into the textarea (length 5→105) and the card count stayed at 1. |
| 3 | "keeps a long paste inline after Ctrl+Shift+V (AC3)" and "… after Cmd+Shift+V (AC3)" (`it.each`): a 500-character paste is not cancelled and adds no card; the next paste without the shortcut converts. "ignores a stale Ctrl+Shift+V older than the bypass window (AC3)": 1500 ms after the keydown, the paste converts. Live Chromium: real Ctrl+Shift+V of 500 characters inserted inline (textarea 105→605) with no new card; a following plain Ctrl+V of the same clipboard made a card (1→2) and the textarea stayed at 605. |
| 4 | "shows preview and size, opens the full text and removes the card (AC4)": first-line preview, "N characters · 33 lines", the dialog "Pasted text" holds the exact full text, Escape closes it, remove deletes the card and focus returns to the textbox. `pasteSnippets.test.ts` › `describePasteSnippet` (3 tests, including the trailing newline). Live: the card read "Pasted text / 300 characters · 3 lines / first line of pasted log"; the timeline dialog `<pre>` held all 371 characters (clientHeight 382 < scrollHeight 408, so it scrolls; no horizontal overflow, scrollWidth = clientWidth = 734). |
| 5 | "sends typed text followed by the pasted_text block (AC5)", "sends a snippet-only message (AC5)", "includes snippets in a queued follow-up (AC5)" (`followUpDelivery: "checkpoint"`), "rejects shell commands with pasted snippets and keeps shell-mode pastes inline". `pasteSnippets.test.ts` › serialize/parse (5 tests, including `<`, `&`, a literal `</pasted_text>`, and reply-snippet XML inside a paste next to real reply snippets). `TimelineEntry.test.tsx` › "renders pasted_text blocks of a user message as snippet cards instead of raw tags". Live: the captured `POST /api/sessions/fixture470/messages` body text started with `Explain these\n\n<pasted_text index="1">` and held blocks 1 and 2 (414 characters; the request was aborted, so no model call). The timeline showed 2 cards, no remove buttons, and no `<pasted_text` in the page text. |
| 6 | `pasteSnippets.test.ts` › `paste snippet limit` (5 tests: default 100, invalid stored values → 100, stored values including 0, invalid saves ignored, storage throwing → 100). `SettingsPage.test.tsx` › "edits the browser-stored paste snippet limit in the appearance tab": the field shows 100, typing 250 stores "250". `Composer.test.tsx` › "follows the stored limit, and 0 turns snippets off (AC6)". Documented default: `docs/session-commands.md` "Pasted text snippets" and `docs/web-ui.md` Settings. Live: with `localStorage` limit 10, a 20-character Ctrl+V made a card. |
| 7 | "keeps multiple snippets in paste order and sends them all (AC7)": 3 pastes give 3 cards; removing the middle one leaves first and third in order; the sent text holds `index="1"` (first) and `index="2"` (third). Live: 2 composer cards were sent as blocks 1 and 2; the timeline fixture shows 2 cards. |

## Check evidence
```text
$ bun run test:web
 Test Files  62 passed (62)
      Tests  933 passed (933)
$ bun run lint
$ eslint webapp/src webapp/vite.config.ts          (exit 0)
$ bun run typecheck
$ tsc -p webapp/tsconfig.json --noEmit              (exit 0)
$ bunx bun@1.4.4 run web:build
✓ built in 947ms                                    (exit 0; usual >500 kB chunk warning only)
$ bun run docs:build
build complete in 5.78s.                            (exit 0)
$ git status --short | grep src/pbi_agent/ | grep -v web/static/app    -> (empty)
$ git status --short | grep -E 'api.ts|types.ts|api-types'             -> (empty)
```
During the build, lint caught `max-h-[60vh]` (shadcn/no-arbitrary-values); I changed it to `max-h-96`. Typecheck caught wrong mock shapes in the new test block; fixed. Both checks were rerun green, as shown above. pytest was not run because no Python file changed.

## Live verification (verify skill, scratch-server recipe)
- Scratch dir: `/tmp/claude-1000/-home-drod-workspace-pbi-agent/27a87728-1956-4f47-abd7-7a0b0665e391/scratchpad/verify`. The DB is a consistent copy of `~/.pbi-agent/sessions.db` (`sessions.db` there, lease cleared in the copy only). The real DB was not touched.
- Fixture: workspace `verify/ws`, with a session `fixture470` inserted into the copy. Its stored user message is `Why does this fail?` plus two `<pasted_text>` blocks (a 371-character traceback with `<`, `&&` and `>`, and a 170-character one-line body), followed by one assistant reply.
- Server: `uv run --directory verify/ws --project <repo> pbi-agent web --port 7437 --no-open` with `PBI_AGENT_SESSION_DB_PATH` set to the copy. I restarted it after the final rebuild; it served `index-Df2yMRVS.js`, which matches the tracked bundle. After the run it was stopped by PID: `fuser 7437/tcp` → exit 1, and `pgrep -af '[p]bi-agent web --port 7437'` prints nothing.
- Driver: `/tmp/claude-1000/-home-drod-workspace-pbi-agent/27a87728-1956-4f47-abd7-7a0b0665e391/scratchpad/verify-scripts/live_paste.py`. It uses Playwright (`uv run --no-project --with playwright`) and the cached headless Chromium `~/.cache/ms-playwright/chromium-1255`, with clipboard permissions granted. Clipboard text is set with `navigator.clipboard.writeText` and pasted with real `Control+V` / `Control+Shift+V` key presses, so Chromium runs its own paste and paste-and-match-style commands. POSTs are intercepted: the local `expand-input` call passes through, and the message POST is recorded and aborted, so no tokens are spent.
- Raw results: `verify/live-result.json`. Screenshots: `verify/shot-composer.png`, `verify/shot-timeline-dialog.png`, `verify/shot-narrow.png`.
- Measurements:
  - Composer card bottom 836 < input top 844.
  - `documentElement` clientWidth/scrollWidth: 1280/1280 at 1280 px and 390/390 at 390 px, so no horizontal page scroll.
  - Dialog `<pre>` 734/734 wide; 382 tall with 408 of content, so it scrolls vertically.
  - Focus after removing a card: `TEXTAREA`.
- The first live run found two issues, and I fixed both:
  - A trailing newline was counted as an extra line ("25 lines" for 24 lines). `describePasteSnippet` now ignores one trailing newline, and a test was added.
  - Removing a card left focus on `<body>`, so the next Ctrl+V went nowhere. Removing a card now refocuses the textarea, and the AC4 test asserts this.
- Only Chromium was checked live; Cmd+Shift+V on macOS Safari was not. The docs say so.

## Assumptions (provisional)
- Implementation: the limit field is a second Appearance panel, "Chat input", rather than a field inside the theme panel, whose description is "Choose the interface color theme." It is still one field in the existing tab. Easy to merge into the first panel if preferred.
- Behaviour: removing a card refocuses the textarea. This is small, not in the plan, and was added because the live paste flow broke without it. Reply-snippet removal is unchanged.
- Behaviour: the line count ignores a single trailing newline, which matches `wc -l`-style intuition for pasted logs.
- The paste card in the timeline sits after reply cards in the same grid; the composer puts paste cards above the input and reply cards below, as the plan says.

## Out of scope / follow-ups (suggestions, not built)
- ArrowUp history, the queued follow-up row and restored input still show the raw `<pasted_text>` text, as reply snippets do today. A shared "strip or rehydrate snippets" helper could fix both.
- A snippet-only message gets a server-built session title starting with the tag. Stripping `<pasted_text>` blocks in title generation would need a backend change, so it was left out.
- Think-ahead for testing: to test the bypass by hand, set the limit to 10 in Settings > Appearance; then short pastes convert, which makes Ctrl/Cmd+Shift+V easy to check.

## Workspace notes
- Unrelated dirty items left as found: `TODO.md` (modified before this stage), and `.agents/factory/tasks/gh-470/` stage files.
- `plan.md` (staged `A` at stage start) and `build-A.md` are no longer present in the task dir, and the index is now empty. I did not delete or unstage them; this happened outside this stage.
- Contradictions left: none. The new claims about the limit and storage appear only in the two edited docs.

## Candidate memory notes
- Live paste checks without the browser pane: Playwright with `executable_path=~/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome`, clipboard permissions granted, `navigator.clipboard.writeText`, then `keyboard.press("Control+Shift+V")`. Headless Chromium runs its native paste commands, so Ctrl+Shift+V bypass logic can be verified for real. [verified 2026-11-30]
- Composer send path for snippets: `serializePasteMessage(paste, serializeReplyMessage(reply, typed))` → `POST /api/sessions/expand-input` → `POST /api/sessions/<id>/messages`; intercept the second request to capture sent text without spending tokens. [verified 2026-11-30]
