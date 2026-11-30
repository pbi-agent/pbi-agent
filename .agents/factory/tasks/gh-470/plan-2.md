# Plan 2: gh-470 — long pastes become composer snippets (frontend only)

plan: ready

Replaces `plan.md`. Follows the human decisions in `task.md`: no backend edit, pasted context in a dedicated XML tag, formatting done by the frontend.

## Summary
A text paste longer than the limit (default 100 characters) in the web chat composer is kept out of the textarea and held as a paste snippet: a card above the input. On send, each snippet is appended to the message text as a `<pasted_text index="n">` block, after the typed text. The timeline parses those blocks back out and shows a card instead of the raw tag. The limit is a browser preference in `localStorage`, edited from one field in the existing Settings > Appearance tab.

This copies the reply-snippet pattern (#362): composer state, XML merge on send, parse and cards in `TimelineEntry.tsx`. The send request, the API and the server are unchanged.

Expected size: 11 hand-written files (3 new, 8 edited), about 350-450 lines, plus the rebuilt tracked bundle.

## Scope limits (hard)
- No edit under `src/pbi_agent/` except the rebuilt bundle `src/pbi_agent/web/static/app/**`.
- No Python tests, no route or schema, no change to `webapp/src/api.ts`, `webapp/src/types.ts` or `webapp/src/api-types.generated.ts`.
- No new Settings tab, no draft persistence across unmount, no rehydration of restored or queued-edit text, no snippet editing, no "insert inline" action, no Kanban task prompt.

## Decisions
| Topic | Decision | Reason |
| --- | --- | --- |
| Where the limit lives | `localStorage` key `pbi-agent.paste-snippet-limit`, default 100. | Human constraint: no backend; the theme and notification preferences already live in the browser. |
| How to change it | One number field "Paste snippet limit" in the existing `AppearanceSettingsSection.tsx`, saved on change. | Satisfies "settings" in AC6 without a new tab; Appearance already holds a browser-stored preference. |
| Limit semantics | A paste becomes a snippet when `text.length > limit`. Whole number `>= 0`; `0` turns the feature off. A missing or invalid stored value means 100. | AC1/AC2 put exactly 100 on the inline side; `0` gives an off switch for one extra line. |
| Reading the limit | The composer calls `getPasteSnippetLimit()` at paste time; no prop, no subscription. | The value is only needed at the moment of a paste; fewest files. |
| Tag | `<pasted_text index="n">\n…\n</pasted_text>`, 1-based index, one block per snippet. | Dedicated tag asked for by the human; consistent with `<reply_snippet index="n">`. |
| Position in sent text | Typed text, blank line, then the blocks joined by newline. With reply snippets: reply blocks, typed text, paste blocks. With no typed text: blocks only. | Keeps the typed text first for `/command` detection and the session title, and gives the clear separation the human wants. |
| Escaping | Content is sent verbatim; only a literal `</pasted_text` in the content is written as `&lt;/pasted_text` and reversed on parse. | Pasted code and logs are full of `<`, `>` and `&`; encoding all of it would change what the model reads. |
| Ctrl/Cmd+Shift+V | The textarea `handleKeyDown` stores a timestamp in a ref when `(ctrlKey or metaKey) and shiftKey and key.toLowerCase() === "v"`. A paste within 1000 ms of it stays inline and clears the ref. | `ClipboardEvent` has no modifier keys; a time window cannot get stuck. |
| Card placement in composer | A row labelled "Pasted snippets" directly before the `data-composer-input-row` element. Reply and image rows stay below. | AC1 says above the input; moving existing rows is out of scope. |
| Card content | Preview = first non-empty line cut to 80 characters; size as "1,234 characters · 12 lines". | AC4. |
| View | Clicking the card opens a shadcn `Dialog` (title "Pasted text", size as description) with the full text in a scrollable `<pre>`. | AC4 "open/expand"; `dialog.tsx` exists and suits long content in both composer and timeline. |
| Remove | X button on the card, only when `onRemove` is passed (composer). | AC4; same shape as `ReplySnippetCard`. |
| Timeline | `UserMessageContent` strips paste blocks first, then reply blocks, and renders read-only `PasteSnippetCard`s in the card area above the text. | Shows a formatted card instead of the raw tag; parsing paste blocks first keeps reply-like XML inside a paste intact. |
| Shell mode | When the input is in shell mode a paste stays inline. Sending `!…` with snippets attached is rejected with "Shell commands cannot include pasted snippets." | A long pasted command is valid shell input; same rule as reply snippets. |
| Send with only snippets | Allowed in send and in queued follow-up. | Same as reply snippets. |
| Clipboard with files, whitespace-only paste | Unchanged: files take the image path; whitespace-only text stays inline. | Existing behaviour; a blank snippet has no preview. |
| Optional issue items (edit, convert to inline) | Not included. | Not acceptance criteria; Ctrl/Cmd+Shift+V covers inline paste. |

## Changes

### Snippet library — new `webapp/src/lib/pasteSnippets.ts`
- `PasteSnippet { id: string; content: string }`.
- `DEFAULT_PASTE_SNIPPET_LIMIT = 100`, `PASTE_SNIPPET_LIMIT_STORAGE_KEY`.
- `getPasteSnippetLimit(): number` and `setPasteSnippetLimit(limit: number): void`, both wrapped in try/catch like `ThemeProvider.tsx`.
- `shouldConvertPaste(text, limit): boolean` — false when the limit is 0, the text is whitespace-only, or `text.length <= limit`.
- `serializePasteMessage(snippets, text): string` and `parsePasteMessage(content): { snippets: string[]; text: string }` — same shape as `replySnippets.ts`; `parse` returns the content untouched when it holds no `<pasted_text`.
- `describePasteSnippet(content): { preview; characters; lines }`.

### Card — new `webapp/src/components/session/PasteSnippetCard.tsx`
- Props `content: string`, `onRemove?: () => void`. `data-testid="paste-snippet-card"`.
- Card body is a button "View pasted text" showing preview and size; it opens the dialog. Remove button "Remove pasted text" when `onRemove` is set.
- shadcn `Dialog` and `Button`, lucide icons, semantic tokens, markup modelled on `ReplySnippetCard.tsx`.

### Composer — `webapp/src/components/session/Composer.tsx`
- State `pasteSnippets` next to `replySnippets`; cleared in `clearComposerDraft`.
- `handleTextareaPaste`: keep the file branch first. Otherwise read `clipboardData.getData("text/plain")`; return without `preventDefault` when the plain-paste timestamp is fresh, shell mode is on, or `shouldConvertPaste` is false. Otherwise `preventDefault` and append a snippet.
- Record the Ctrl/Cmd+Shift+V timestamp at the top of the textarea `handleKeyDown`, before the completion branches.
- Mirror every place that tests `replySnippets.length` (empty-send guards in `submitValue` and `queueFollowUp`, the follow-up draft check near line 764, `hasReplySnippets` near line 742) so a snippet-only message can be sent and queued. Add the shell rejection in `submitValue`.
- Sent text in both paths: `serializePasteMessage(pasteSnippets, serializeReplyMessage(replySnippets, trimmed))`.
- Render the "Pasted snippets" row before the input row; `onRemove` only while `composerInputAvailable`.

### Timeline — `webapp/src/components/session/TimelineEntry.tsx`
- In `UserMessageContent`: `parsePasteMessage(content)`, then `parseReplyMessage` on the remaining text; render paste cards in the existing card grid. The collapse check keeps using the stripped text.

### Setting — `webapp/src/components/settings/AppearanceSettingsSection.tsx`
- One `Field` with a number `Input` (min 0, step 1), label "Paste snippet limit", description: "Text pasted into the chat input that is longer than this many characters becomes a snippet card. Default 100. Set 0 to turn it off. Stored in this browser." Valid whole numbers are saved on change; other values are not saved.

### Docs
- `docs/session-commands.md`: two quick-reference rows (long paste; <kbd>Ctrl</kbd>/<kbd>Cmd</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd>) and a new section "Pasted text snippets" after "Image uploads from the composer": the limit and its default of 100, where to change it and that it is stored per browser, the card (preview, size, view, remove), multiple snippets, that snippets are sent after the typed text in `<pasted_text>` tags, the bypass shortcut and its limits (context-menu paste always follows the limit; Safari not verified), and shell mode.
- `docs/web-ui.md`: one Settings bullet for the Appearance field (default 100, `0` off, browser-stored) linking to the new section. Note there that it is not kept under `~/.pbi-agent/`.

### Bundle
- Rebuild `src/pbi_agent/web/static/app/**` with the CI-pinned Bun: `bunx bun@1.4.4 run web:build` (local Bun is 1.4.5).

## Files
New: `webapp/src/lib/pasteSnippets.ts`, `webapp/src/lib/pasteSnippets.test.ts`, `webapp/src/components/session/PasteSnippetCard.tsx`.

Edited: `Composer.tsx`, `Composer.test.tsx`, `TimelineEntry.tsx`, `TimelineEntry.test.tsx` (all under `webapp/src/components/session/`), `webapp/src/components/settings/AppearanceSettingsSection.tsx`, `webapp/src/components/settings/SettingsPage.test.tsx`, `docs/session-commands.md`, `docs/web-ui.md`.

Generated: `src/pbi_agent/web/static/app/**`.

## Build groups
One group. The diff is small and every part depends on the snippet library, so splitting adds nothing. Order inside the group: library and its tests, card, composer, timeline, setting, docs, bundle, full validation.

## Test plan (`acceptance_tests`)
| AC | Proof |
| --- | --- |
| 1 | `Composer.test.tsx`: a 101-character text paste is cancelled (`fireEvent.paste` returns false), one `paste-snippet-card` appears in the "Pasted snippets" row, that row precedes the input row in the DOM, and the textarea value is unchanged. |
| 2 | `Composer.test.tsx`: a 100-character paste is not cancelled and no card appears. `pasteSnippets.test.ts`: `shouldConvertPaste` at 100 and 101. |
| 3 | `Composer.test.tsx`: keydown `V` with `ctrlKey+shiftKey`, then a 500-character paste: not cancelled, no card; the same with `metaKey`; a later paste without the shortcut converts again. Verify stage records a live Chromium check. |
| 4 | `Composer.test.tsx`: the card shows the first-line preview and "N characters · M lines"; clicking it opens the dialog with the full text; the remove button deletes the card. `pasteSnippets.test.ts`: `describePasteSnippet`. |
| 5 | `Composer.test.tsx`: submit with typed text and a snippet calls `onSubmit` with text that starts with the typed text and ends with the `<pasted_text index="1">` block holding the exact pasted content; the same for a queued follow-up; a snippet-only send works; `!cmd` with a snippet is rejected. `pasteSnippets.test.ts`: serialize/parse round trip, including `<`, `&`, a literal `</pasted_text>` and a message that also has reply snippets. `TimelineEntry.test.tsx`: a stored message renders the cards and the typed text, and the raw tag is not in the document. |
| 6 | `pasteSnippets.test.ts`: `getPasteSnippetLimit` returns 100 when nothing or an invalid value is stored and returns a stored value. `SettingsPage.test.tsx`: the Appearance field shows 100 and typing 250 stores 250 under the key. `Composer.test.tsx`: with 10 stored, a 20-character paste converts; with 0 stored, a 500-character paste stays inline. Documented default: `docs/session-commands.md` and `docs/web-ui.md`. |
| 7 | `Composer.test.tsx`: two pastes give two cards and the sent text holds `index="1"` and `index="2"` blocks in paste order; removing one leaves the other. |

Extra case: a paste in shell mode stays inline. Tests that set the storage key must clear it in `afterEach`.

The builder copies this table into `build.md` with the final test names. Check `docs`: the two doc edits plus `bun run docs:build`.

## Validation commands
```text
bunx vitest run --config webapp/vitest.config.ts webapp/src/lib/pasteSnippets.test.ts webapp/src/components/session webapp/src/components/settings   # while building
bun run test:web
bun run lint
bun run typecheck
bunx bun@1.4.4 run web:build
bun run docs:build
git status --short        # must show nothing under src/pbi_agent/ except web/static/app, and no api.ts, types.ts or api-types.generated.ts
```
No Python command is needed: no Python file changes.

## Risk
Reassessed against `profiles.md` for this diff: no path trigger applies (no provider, shell, session store, web API contract, workflow or dependency file), and the hand-written diff is about 11 files and under 500 lines. The rebuilt bundle adds generated files on top. On its own this plan would rate `normal`. The task stays `high` because risk only raises; release remains the single human approval.

## Assumptions and known limits
- Length is the JavaScript string length of the clipboard `text/plain` value.
- The limit is per browser and is not written to `~/.pbi-agent/config.json`. This is the human's choice and the docs say so.
- Snippets are lost when the composer unmounts, as reply snippets and pending images are today.
- ArrowUp history, the queued follow-up row and restored input show the serialized text with the tags, as they already do for reply snippets. Left as a possible follow-up.
- A snippet-only message gets a session title that starts with the tag, because titles are built on the server. Not changed.
- The server still expands `@file` mentions over the whole sent text, as it does for an inline paste today.
- A context-menu paste cannot be detected as plain and always follows the limit. Safari's handling of Cmd+Shift+V is not verified.
- Pasted content that already contains the literal text `&lt;/pasted_text` is shown with that part unescaped. Accepted as negligible.
