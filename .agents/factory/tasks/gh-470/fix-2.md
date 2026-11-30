fix: done

## Findings fixed

1. quality-1 (major) "Derive one snippet flag and one message builder", `webapp/src/components/session/Composer.tsx`.
   - Added `const hasSnippets = replySnippets.length + pasteSnippets.length > 0` right after the snippet state declarations.
   - Added `buildMessageText(trimmed)` (`useCallback` over `pasteSnippets`/`replySnippets`) that returns `serializePasteMessage(pasteSnippets, serializeReplyMessage(replySnippets, trimmed))`.
   - Replaced the four repeated presence checks with `hasSnippets`: the `useComposerActions` arg, `showFollowUpSubmitButton`, and the empty-message guards in `submitValue` and `queueFollowUp`.
   - Both send paths (`submitValue`, `queueFollowUp`) now use `buildMessageText(trimmed)`. I updated their `useCallback` dependency lists to match. `submitValue` keeps `replySnippets.length`/`pasteSnippets.length` for its two shell-command error messages, which differ by snippet kind.
   - Renamed the `ComposerActions` hook prop from `hasReplySnippets` to `hasSnippets` (type, default and both uses in `webapp/src/components/session/ComposerActions.tsx`). Grep found no other caller and no test that uses the old name, so no test needed editing.

Behaviour is unchanged. No findings were left unfixed or disputed.

## Files changed

- webapp/src/components/session/Composer.tsx
- webapp/src/components/session/ComposerActions.tsx
- src/pbi_agent/web/static/app/ (tracked bundle rebuilt, hashed asset names changed)

There were no backend edits: nothing outside `src/pbi_agent/web/static/` changed under `src/pbi_agent/`.

## Validation

```text
$ bunx bun@1.4.4 run web:build        -> exit 0 (only the usual chunk-size warning)
$ bun run test:web
 Test Files  62 passed (62)
      Tests  934 passed (934)
$ bun run lint                         -> eslint webapp/src webapp/vite.config.ts, exit 0
$ bun run typecheck                    -> tsc -p webapp/tsconfig.json --noEmit, exit 0
$ git diff --check                     -> exit 0
```
