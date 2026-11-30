# Plan: gh-470 — convert long pastes into composer snippets

plan: ready

## Summary
A text paste longer than a threshold (default 100 characters) in the web chat composer becomes a paste snippet: a card above the input box, kept in composer state, merged into the message text as `<pasted_text>` blocks on send, and parsed back into cards in the timeline. This follows the reply-snippet pattern (#362) and needs no change to the send API. The threshold is a server setting, `web.paste_snippet_threshold` in `~/.pbi-agent/config.json`, editable from a new Settings tab. That adds one config route and one bootstrap field, so the web API contract changes and risk stays high.

Expected size: about 22 source files, 700-900 lines, plus the rebuilt static bundle.

## Decisions
| Unknown | Decision | Reason |
| --- | --- | --- |
| Where the limit lives | Server config: `WebConfig.paste_snippet_threshold: int = 100`, exposed in the config bootstrap and saved through `PUT /api/config/paste-snippet-threshold`, edited in a new Settings tab "Composer". No CLI subcommand. | Matches "settings or config file" in AC6 and the `retention_days` precedent; a CLI adds guides and `test_doc` work that no criterion asks for. |
| Threshold semantics | A paste becomes a snippet when `text.length > threshold`. Integer, `>= 0`; `0` turns the feature off. No upper bound. | AC1/AC2 put exactly 100 characters on the inline side; users need a way to switch it off. |
| Bad stored value | A missing, non-integer, boolean or negative `paste_snippet_threshold` in `config.json` falls back to 100 for that field only; the other `web` fields are kept. | The current parser resets the whole `web` section on one bad field, which would drop the active profile. |
| Ctrl/Cmd+Shift+V | The textarea `keydown` handler records a timestamp in a ref when `(ctrlKey or metaKey) and shiftKey and key.toLowerCase() === "v"`. The paste handler treats a paste as plain when that timestamp is under 1000 ms old, then clears it. | `ClipboardEvent` carries no modifier keys; a time window avoids a stuck flag if no paste event follows. |
| Browser coverage | Verified target is Chromium; Firefox fires `paste` for the same shortcut. Safari is not verified and is documented as such. A context-menu paste always follows the threshold. | Only keyboard pastes can be detected this way. |
| Tag | `<pasted_text index="n">\n…\n</pasted_text>`, one block per snippet, 1-based index. | Self-describing for the model and consistent with `<reply_snippet index="n">`. |
| Placement in sent text | After the typed text: `text`, blank line, blocks joined by newline. With reply snippets the order is reply blocks, typed text, paste blocks. With no typed text, blocks only. | Keeps `/command` detection and the 80-character session title on the typed text. |
| Escaping | Content is sent verbatim. Only a literal `</pasted_text` inside the content is written as `&lt;/pasted_text` and reversed on parse. `escapeXmlText` is not reused. | Pasted code, HTML and logs are full of `<`, `>` and `&`; entity-encoding all of it would change what the model reads. |
| Card placement | Paste snippet cards render in a row directly above the input box (before `data-composer-input-row`). Reply snippet and image rows stay below, unchanged. | AC1 says above the input; moving the existing rows is out of scope. |
| Expand UI | The card opens a shadcn `Dialog` with the full text in a scrollable `<pre>`. | `dialog.tsx` already exists; a dialog fits long content better than inline expansion in the composer. |
| Convert back to inline (optional) | Included: an "Insert inline" button in the dialog appends the content to the input (after a newline when the input is not empty) and removes the snippet. | Small, and gives a recovery path when a context-menu paste was meant inline. |
| Edit in expanded view (optional) | Not included. | Not an acceptance criterion; "Insert inline" covers the need. |
| Shell mode | When the input starts with `!`, a paste always goes inline. Sending `!…` with paste snippets attached is rejected with "Shell commands cannot include pasted snippets." | A long pasted command is valid shell input; snippets cannot ride on a shell command (same rule as reply snippets). |
| Send with only snippets | Allowed in both `submitValue` and `queueFollowUp`. | Same as reply snippets. |
| Clipboard with files | Unchanged: files win and go through the image path. | Existing behaviour; not part of the request. |
| Whitespace-only paste | Stays inline. | A blank snippet has no preview. |
| Draft across unmount | Paste snippets are kept in the in-memory draft store with the text. | Today a long paste survives a route change as draft text; turning it into a snippet must not lose it. |
| ArrowUp history | History entries use the typed text only (paste blocks stripped; entries left empty are skipped). | Recalling several thousand characters of serialized blocks into the textarea is not useful. |
| Restored input and queued "Edit" | The raw text is parsed: typed text goes to the input and the paste blocks become snippets again. The queued follow-up row shows the typed text plus "N pasted snippet(s)". | Restores the state the user had before queueing. |
| Timeline | `UserMessageContent` parses paste blocks and shows read-only cards (view only) beside the reply cards, above the text. | Same treatment as reply snippets. |
| Kanban task prompt | Out of scope. | The issue is about the chat input. |

## Interface changes
- `config.json`: new key `web.paste_snippet_threshold` (int, default 100). A missing key means 100; no migration.
- `GET /api/config/bootstrap`: new required field `paste_snippet_threshold: int`.
- New `PUT /api/config/paste-snippet-threshold`, `If-Match` revision header like the other config routes. Request `{ "threshold": int >= 0 }`, response `{ "paste_snippet_threshold": int, "config_revision": str }`. A negative value returns 422.
- `webapp/src/api.ts`: `updatePasteSnippetThreshold(threshold, configRevision)`. `webapp/src/types.ts`: `ConfigBootstrapPayload.paste_snippet_threshold: number`. `webapp/src/api-types.generated.ts` regenerated with `bun run web:api-types`.
- `Composer` prop `pasteSnippetThreshold?: number` (default `DEFAULT_PASTE_SNIPPET_THRESHOLD = 100`).
- Message text format: `<pasted_text index="n">` blocks as described above. No change to the send request schema.

## Build groups (in order)

### Group A — backend setting and API
- `src/pbi_agent/config.py`: add the field to `WebConfig`; parse it in `_web_config_from_payload` with the per-field fallback (exclude `bool`); write it in `_internal_config_payload`; add `update_paste_snippet_threshold(*, threshold, expected_revision=None) -> tuple[int, str]`, raising `ConfigError("Paste snippet threshold must be 0 or greater.")` for negatives.
- `src/pbi_agent/web/session/configuration.py`: add the field to the bootstrap payload and a manager method `update_paste_snippet_threshold`, modelled on `update_maintenance_config`.
- `src/pbi_agent/web/api/schemas/config.py` and `routes/config.py`: request/response models, the bootstrap field and the route, modelled on `/stt-provider`.
- Run `bun run web:api-types`.
- Tests: `tests/test_internal_config.py` (default 100; save and reload; negative rejected; bad stored value resets only that field and keeps `active_profile_id`), `tests/test_web_serve.py` (bootstrap carries 100; PUT stores 250 and bootstrap reflects it; PUT `-1` gives 422; PUT `0` accepted).
- Check: `uv run pytest tests/test_internal_config.py tests/test_web_serve.py tests/test_api_types_codegen.py` with `HOME=<scratch dir>`.

### Group B — snippet library, card, composer, timeline
- New `webapp/src/lib/pasteSnippets.ts`: `PasteSnippet { id, content }`, `DEFAULT_PASTE_SNIPPET_THRESHOLD`, `shouldConvertPaste(text, threshold)` (false when threshold is 0, text is whitespace-only, or length is not over the threshold), `serializePasteMessage(snippets, text)`, `parsePasteMessage(content) -> { snippets: string[], text }`, `describePasteSnippet(content) -> { preview, characters, lines }` (preview is the first non-empty line, cut to 80 characters).
- New `webapp/src/components/session/PasteSnippetCard.tsx`: one compact card with `data-testid="paste-snippet-card"`, showing the preview and the size as "1,234 characters · 12 lines". Clicking it (button labelled "View pasted text") opens the dialog with title "Pasted text", the size as description and the full content. Optional props `onRemove` (X button "Remove pasted text", plus "Remove" in the dialog) and `onInsertInline` ("Insert inline" in the dialog). Without them the card is read-only. Use shadcn `Dialog`, `Button`, lucide icons and semantic tokens.
- `webapp/src/lib/composerDraft.ts`: also store paste snippets (`getComposerDraftPasteSnippets`, `setComposerDraftPasteSnippets`); `resetComposerDraft` clears both.
- `Composer.tsx`:
  - State `pasteSnippets`, initialised from the draft store and synced back to it; cleared in `clearComposerDraft`.
  - `handleTextareaPaste`: keep the file branch first. Otherwise read `clipboardData.getData("text/plain")`; if the plain-paste flag is fresh, or shell mode is on, or `shouldConvertPaste` is false, return without `preventDefault`. Otherwise `preventDefault` and append a snippet.
  - Record the Ctrl/Cmd+Shift+V timestamp at the top of the textarea `handleKeyDown`, before the completion branches.
  - `submitValue` and `queueFollowUp`: the empty guard also counts paste snippets; add the shell rejection in `submitValue`; text becomes `serializePasteMessage(pasteSnippets, serializeReplyMessage(replySnippets, trimmed))`.
  - Render the card row above the input row, labelled "Pasted snippets", with remove and insert-inline wired while `composerInputAvailable`.
  - One helper that applies raw restored text (parse, set input, append snippets), used by the `restoredInput` effect and the queued "Edit" button. The queued row shows the parsed text and the snippet count.
- `SessionPage.tsx`: `composerInputHistory` uses `parsePasteMessage(item.content).text` and skips empty results.
- `TimelineEntry.tsx`: parse paste blocks after reply blocks and render read-only `PasteSnippetCard`s in the existing card grid.
- Tests: see Test plan.
- Check: `bunx vitest run --config webapp/vitest.config.ts webapp/src/lib/pasteSnippets.test.ts webapp/src/components/session`.

### Group C — settings UI and wiring
- New `webapp/src/components/settings/ComposerSettingsSection.tsx`, modelled on `MaintenanceSettingsSection`: number input "Paste snippet threshold", description stating the default of 100 and that 0 turns it off; client check for a whole number `>= 0`.
- `SettingsPage.tsx`: tab id `composer`, label "Composer", description "Paste snippets", in the "General" group after Profile; save handler calling `updatePasteSnippetThreshold` then `invalidateBoth`.
- `api.ts`, `types.ts` as listed under Interface changes.
- `SessionPage.tsx`: pass `pasteSnippetThreshold={configBootstrap?.paste_snippet_threshold}` (use the existing bootstrap query variable) to `Composer`.
- Add `paste_snippet_threshold: 100` to every bootstrap fixture: `SettingsPage.test.tsx`, `SessionPage.test.tsx`, `BoardPage.test.tsx`, `AppShell.test.tsx`.
- Check: `bun run typecheck` and the Settings and Session test files.

### Group D — docs, bundle, full validation
- `docs/session-commands.md`: quick-reference rows for a long paste and for <kbd>Ctrl</kbd>/<kbd>Cmd</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd>; new section "Pasted text snippets" after "Image uploads from the composer" covering the threshold and its default of 100, the card (preview, size, view, remove, insert inline), multiple snippets, how snippets are sent, the bypass shortcut and its limits (context-menu paste, Safari not verified), shell mode, and where to change the threshold.
- `docs/web-ui.md`: one Settings bullet for the Composer tab and `web.paste_snippet_threshold` (default 100, 0 off), linking to the new section.
- Rebuild the tracked bundle with the CI-pinned Bun: `bunx bun@1.4.4 run web:build` (local Bun is 1.4.5).
- Run the full validation below and record the criterion mapping in `build.md`.

## Test plan
| AC | Proof |
| --- | --- |
| 1 | `Composer.test.tsx`: a 101-character text paste is cancelled (`fireEvent.paste` returns false), a paste snippet card appears in the "Pasted snippets" row, which precedes the input row in the DOM, and the textarea value is unchanged. |
| 2 | `Composer.test.tsx`: a 100-character paste is not cancelled and no card appears. `pasteSnippets.test.ts`: `shouldConvertPaste` boundary at 100/101. |
| 3 | `Composer.test.tsx`: keydown `V` with `ctrlKey+shiftKey`, then a 500-character paste: not cancelled, no card; same with `metaKey`. A later paste without the shortcut converts again. Live Chromium check is recorded by verify. |
| 4 | `Composer.test.tsx` or a new `PasteSnippetCard.test.tsx`: the card shows the first-line preview and "N characters · M lines"; clicking opens the dialog with the full text; remove deletes the card; "Insert inline" moves the content into the textarea. |
| 5 | `Composer.test.tsx`: submit with typed text and a snippet calls `onSubmit` with text ending in the `<pasted_text index="1">` block containing the exact pasted content; the same for a queued follow-up; send with only a snippet works; `!cmd` with a snippet is rejected. `pasteSnippets.test.ts`: serialize/parse round trip, including content with `<`, `&` and a literal `</pasted_text>`, and combined with reply snippets. `TimelineEntry.test.tsx`: a stored message renders the cards and the text without the blocks. |
| 6 | Python tests in Group A; `SettingsPage.test.tsx`: saving 250 calls `updatePasteSnippetThreshold(250, revision)` and a fractional or negative value is rejected; `Composer.test.tsx`: with `pasteSnippetThreshold={10}` a 20-character paste converts, and with `0` a 500-character paste stays inline; `SessionPage.test.tsx`: the bootstrap value reaches the composer. Documented default: `docs/session-commands.md` and `docs/web-ui.md`. |
| 7 | `Composer.test.tsx`: two pastes give two cards and the sent text holds `index="1"` and `index="2"` blocks in paste order; removing one leaves the other. |

Extra cases: the draft store restores snippets after unmount and remount; `restoredInput` with blocks rehydrates snippets; history entries are stripped of blocks; a paste in shell mode stays inline.

Profile checks: `acceptance_tests` is the table above, copied into `build.md` with test names. `docs` is Group D plus `bun run docs:build`.

## Validation commands
```text
HOME=<scratch dir> uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run basedpyright
bun run web:api-types        # regen; tests/test_api_types_codegen.py checks it is current
bun run test:web
bun run lint
bun run typecheck
bunx bun@1.4.4 run web:build
bun run docs:build
```
If `tests/test_web_serve.py::test_lost_manager_lease_rejects_new_live_sessions` is the only failure, follow the flaky-test rule in `AGENTS.md`.

## Assumptions and limits
- Length is measured as JavaScript string length of the clipboard `text/plain` value.
- The server still expands `@file` mentions over the whole sent text, so mention-like tokens inside a snippet are treated as they are for an inline paste today. Not changed.
- A message sent with only snippets and no typed text gets a session title starting with the tag, as reply snippets do today. Stripping blocks from titles on the server is left as a follow-up.
- Older clients are not a concern: the SPA bundle ships with the server, so the new required bootstrap field needs no compatibility handling.
- No CLI, no Kanban task prompt, no snippet editing, no move of the reply or image rows.
