findings: 1

### Code Quality Findings

- title: Derive one snippet flag and one message builder
- severity: major
- file:line: webapp/src/components/session/Composer.tsx:1103
- issue: The already 1.9k-line Composer now repeats `replySnippets.length > 0 || pasteSnippets.length > 0` at lines 752, 774, 1103, 1157 and the nested serialize chain at 1131/1166. The `hasReplySnippets` prop now also carries paste snippets, so its name no longer matches what it holds.
- fix: Add `const hasSnippets = replySnippets.length + pasteSnippets.length > 0` and a `buildMessageText(trimmed)` callback used by both send paths. Rename the `ComposerActions` prop to `hasSnippets`.

### Overall Assessment

The change can land once the repeated snippet checks in the busy Composer are collapsed into one flag and one builder.
