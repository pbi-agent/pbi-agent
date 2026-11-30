findings: 1

### Findings

#### [P3] Detect Ctrl/Cmd+Shift+V by physical key too, not only `event.key`

- title: Detect Ctrl/Cmd+Shift+V by physical key too, not only `event.key`
- priority: 3
- confidence_score: 0.5
- absolute_file_path: /home/drod/workspace/pbi-agent/webapp/src/components/session/Composer.tsx
- line_range: 1258-1260
- The bypass only arms when `event.key.toLowerCase() === "v"`. On a non-Latin keyboard layout (for example Russian or Greek on Linux or Windows Chromium), `event.key` for that key is the layout character (`"м"`, `"ω"`), but the browser still runs its paste-as-plain-text command for Ctrl+Shift+V. In that case the timestamp is never recorded and a long paste still becomes a snippet, so AC3 ("pastes the full text inline, regardless of length") fails for those users. The repo already handles this elsewhere: the shortcut matcher in `SessionPage.tsx:145-147` also accepts `event.code.toLowerCase() === "keyv"`. Adding the same `event.code === "KeyV"` fallback here would fix it. The impact is limited to users with non-Latin layouts.

### Overall Correctness

- overall_correctness: patch is correct
- overall_explanation: The change is frontend only, as the human decided: no files under `src/pbi_agent/` change except the rebuilt bundle, and `api.ts`, `types.ts` and the generated types are untouched. Each of the 7 acceptance criteria maps to a Vitest case or to a live check recorded in build.md, and the docs are updated. A targeted rerun passed (4 files, 227 tests), and the rebuilt bundle includes the new `pasteSnippets` chunk. Serialize and parse handle escaping and the order relative to reply snippets correctly; reply quotes are XML-escaped, so parsing paste blocks first is safe. The one finding only affects the bypass shortcut on non-Latin keyboard layouts.
- overall_confidence_score: 0.8
