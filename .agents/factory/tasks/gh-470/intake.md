# Intake: gh-470 — convert long pastes into composer snippets

## Summary
The web composer does nothing special with text pastes today: `handleTextareaPaste` handles only clipboard files (images), so text of any length goes into the textarea as normal. No snippet-on-paste feature exists and no other issue asks for one. The reply-to-selection feature (#362) is a close, working precedent. It keeps snippet state in the composer, serializes it into the message text as XML on send, and parses it back into cards in the timeline, all in the frontend. The only part that may need backend or API work is the configurable limit. The planner can settle every open question, so the task can proceed.

## Findings
- `webapp/src/components/session/Composer.tsx:1361-1378` — `handleTextareaPaste` collects `clipboardData.items` with `kind === "file"` and returns early when there are none, without `preventDefault`. Text pastes therefore fall through to the browser's own insert. This is where the length check goes. (confirmed, see Reproduction)
- `Composer.tsx:436-437` — the composer keeps attachment state in local React state: `pendingImages: PendingImage[]` and `replySnippets: ReplySnippet[]`. Paste-snippet state fits next to them (`useState<PasteSnippet[]>`). `clearComposerDraft` (`:1034-1047`) resets both after a send and would need to reset the new state too.
- `Composer.tsx:1088-1127` (`submitValue`) and `:1129-1164` (`queueFollowUp`) — both build the outgoing text with `serializeReplyMessage(replySnippets, trimmed)` and send images separately. `onSubmit({ text, images, followUpDelivery? })` is the single send path. Snippet content can be merged on the client the same way, with no API or schema change. Both paths also need the "not empty when only snippets" guards (`!trimmed && replySnippets.length === 0`) and the `!` shell-mode rejection (`:1093-1096`).
- `webapp/src/lib/replySnippets.ts` — `serializeReplyMessage` puts escaped `<reply_snippet index="n">…</reply_snippet>` blocks before the text, and `parseReplyMessage` strips them back out with a regex. This is the pattern to copy for something like `<pasted_text>` blocks (inferred design; the planner decides the tag and its placement). Tests are in `webapp/src/lib/replySnippets.test.ts`.
- `webapp/src/components/session/TimelineEntry.tsx:169-209` — `UserMessageContent` calls `parseReplyMessage(content)` and renders the snippets as `ReplySnippetCard`s above the text. A paste-snippet parse and card would go here as well. Long user text already collapses (`isLongUserContent`, `:150-155`).
- `webapp/src/components/session/ReplySnippetCard.tsx` — an existing small card with a remove button (`line-clamp-4` preview). A paste card needs a preview, size (characters/lines) and an expand/view affordance. That could be a new component, a generalized version of this card, or a shadcn Dialog/Collapsible.
- `Composer.tsx:1835-1853` — the reply-snippet card grid sits just under the input, and the pending-image grid follows at `:1855`. The issue asks for the snippet to appear "above the input". The current attachment row sits below the textarea, so the planner should pick placement consistent with the existing chips (inferred).
- Ctrl/Cmd+Shift+V: `ClipboardEvent` carries no modifier keys. The bypass needs a keydown handler (the composer already has `handleKeyDown` / `handleComposerKeyDownCapture`, `:1318`, `:1410`) that sets a "plain paste" flag, which the paste handler then reads. Chromium and Firefox fire `paste` for Ctrl+Shift+V. Whether Safari fires it for Cmd+Shift+V is unverified (inferred). A context-menu paste cannot be bypassed this way.
- `webapp/src/lib/composerDraft.ts` — the unsent draft survives route changes but keeps only text. Reply snippets and images are already lost when the composer unmounts. Paste snippets would behave the same unless the planner extends the draft store.
- `webapp/src/components/session/SessionPage.tsx:1149-1163` — ArrowUp input history uses the raw `item.content`, and `restoredInput` (`Composer.tsx:950-965`, from cancelled queued follow-ups) puts the raw text back. Both would show the serialized snippet XML, which already happens with reply snippets today. Existing behaviour; the planner decides.
- `src/pbi_agent/web/session/live_sessions.py:497-527` and `serializers.py:527-530` — the session title comes from the first 80 characters of the sent text, or from `session_titles.generate_title(text)`. Snippet blocks placed before the text would end up in the title. Reply snippets have the same problem today. Putting paste snippets after the text, or stripping them for the title, is a planner choice.
- Configurable limit, server option: `src/pbi_agent/config.py:541-545` `WebConfig` (`active_profile_id`, `stt_provider_id`, `prompt_enhancement_profile_id`) is stored in `~/.pbi-agent/config.json`. It is parsed by `_web_config_from_payload` (`:2186-2205`), which returns a default `WebConfig()` for the whole section if any one field has the wrong type (so a bad new field would wipe the other web settings), and written at `:2313`. It reaches the UI through `configuration.py:142-145` → `ConfigBootstrapResponse` (`schemas/config.py:553`) → `fetchConfigBootstrap` (`SessionPage.tsx:357`). `MaintenanceConfig.retention_days` (`config.py:549-554`, `PUT /api/config/maintenance` `routes/config.py:112`, `MaintenanceSettingsSection.tsx`, `api.ts:1582`, CLI `pbi-agent config maintenance`) is a full precedent for a numeric setting with validation, a route, a Settings UI section and a CLI. Choosing this option touches web API contracts, which is a high-risk trigger, and requires `bun run web:api-types` regeneration (`test_api_types_codegen.py`). Missing keys fall back to defaults, so no migration is needed (fits the MEMORY no-migration rule).
- Configurable limit, client option: the frontend already uses browser storage for prefs (theme `pbi-agent-theme`). A localStorage setting would avoid any API change, but the value would not live in a "config file" and would be per-browser (inferred).
- `webapp/src/components/board/TaskModal.tsx:174,255` — the Kanban task prompt has its own image-only paste handler. The issue is about the chat input, so this is out of scope unless the planner says otherwise.
- Docs: `docs/session-commands.md` covers composer syntax and shortcuts (quick-reference table `:12-27`, "Image uploads from the composer" `:212-216`) and is the natural home for the paste-snippet behaviour and the Ctrl/Cmd+Shift+V bypass. `docs/web-ui.md:78-90` (Settings) and `:100-104` (image paste) cover the setting if it goes in Settings. Reply snippets appear only in `docs/changelog/v0.42.0.md` and have no feature docs.
- Duplicate check: `gh issue list --state all --search paste` finds only #470. `git log --grep=paste|snippet` shows #226 (task image paste), #362 (reply snippets) and #399 (bash snippets), none of which do snippet-on-paste. Not a duplicate.
- Base state: `bunx vitest run src/components/session/Composer.test.tsx src/lib/replySnippets.test.ts` → 2 files, 80 tests passed. `Composer.test.tsx` has no paste tests at all.
- Working tree: `TODO.md` modified and `.agents/factory/tasks/gh-470/` untracked. Neither overlaps the task scope. The built static bundle `src/pbi_agent/web/static/app/**` is tracked, so a rebuild adds churn to the diff.

## Reproduction
Scratch vitest test (outside the repo) that renders `Composer`, dispatches a 250-character text-only `paste` event, and asserts the event is not cancelled, meaning the composer leaves text paste to the browser:

- test: `/tmp/claude-1000/-home-drod-workspace-pbi-agent/27a87728-1956-4f47-abd7-7a0b0665e391/scratchpad/repro/paste.test.tsx`
- config: `/tmp/claude-1000/-home-drod-workspace-pbi-agent/27a87728-1956-4f47-abd7-7a0b0665e391/scratchpad/repro/vitest.scratch.config.mts` (merges `webapp/vitest.config.ts`, relaxes `fs.strict`, aliases react/testing-library)

```text
$ bunx vitest run --config <scratch>/vitest.scratch.config.mts --dir <scratch>/repro
 Test Files  1 passed (1)
      Tests  1 passed (1)
```

Confirmed on base: a long text paste is not intercepted and no snippet card is created. The test does not check the inserted text, because jsdom does not run the browser's default paste action. No live browser run was done; the code path at `Composer.tsx:1361-1369` is clear.

## Unknowns
- Where the limit lives: server `web` config (Settings UI section plus a route, optional CLI `pbi-agent config ...`, api-types regen; matches "settings or config file") or browser localStorage (frontend-only, per-browser). Both satisfy AC6. The planner can decide; the server option is recommended for consistency with `retention_days`. Also to settle: the field name, validation (minimum; whether 0 or null disables the feature) and whether a bad value only resets that field.
- Serialization: the tag name and its position relative to the text (before, like reply snippets, or after, which keeps session titles clean); how combined reply and paste snippets order; escaping (reuse `escapeXmlText`). Planner.
- Ctrl/Cmd+Shift+V detection through keydown; Safari support unknown. Planner, checked in verify (Chromium).
- Optional items in the issue (edit in the expanded view, convert back to inline): not acceptance criteria. Planner decides whether to include them.
- Snippet placement (the issue says above the input; existing chips sit below) and expand UI (Dialog vs. inline expand). Planner, following shadcn rules in `AGENTS.md`.
- Edge cases: snippets combined with `!` shell mode (reject, as reply snippets do); send with only snippets and empty text (allow); whether snippets survive composer unmount through `composerDraft.ts`; history and restored input showing raw XML. Planner.
- No item needs a human.

## Scope estimate
- Surfaces: frontend; python and web API if the limit is a server setting; docs.
- Likely files or areas: `webapp/src/components/session/Composer.tsx`, new `webapp/src/lib/pasteSnippets.ts` (+ test), new or generalized snippet card component, `TimelineEntry.tsx` (+ test), `Composer.test.tsx`, `SessionPage.tsx` (pass the limit). Server-config option adds: `src/pbi_agent/config.py`, `src/pbi_agent/web/session/configuration.py`, `src/pbi_agent/web/api/schemas/config.py`, `src/pbi_agent/web/api/routes/config.py`, `webapp/src/api.ts`, `webapp/src/types.ts`, `webapp/src/api-types.generated.ts`, `webapp/src/components/settings/SettingsPage.tsx` (or a new section) and tests (`tests/test_internal_config.py`, `tests/test_web_serve.py`, `SettingsPage.test.tsx`). Docs: `docs/session-commands.md`, `docs/web-ui.md`. Plus the rebuilt static bundle.
- Size: about 8 files / 400 lines for the frontend-only option; about 18-20 source files / 600-900 lines for the server-config option (excluding the bundle).

## Risk and profile
- risk: high — confirmed. Triggers: web API contracts (`routes`, `schemas`, `webapp/src/api.ts`, `webapp/src/types.ts`) if the limit is a server setting, and a diff likely over 15 files or 500 lines with that option. Even the frontend-only option changes the message send path and the timeline parsing. Risk never goes down.
- profile: keep `build` — this is a new capability.

## Verdict
intake: proceed — the feature does not exist yet, the reply-snippet code is a clear precedent for state, send and timeline, and the planner can settle every remaining unknown.
