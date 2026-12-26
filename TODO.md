# Workspace panel redesign

- [x] Study the right panel and its tabs; list the problems.
- [x] Decide the design: one card with a tab line and a status line, Diff/Full as one document, full mode, `Esc` steps back.
- [x] Server: return a whole file with its changes, follow renames, list changed files with line counts; Python tests pass.
- [x] Diff model: parse, fold, pair changed lines and mark changed words; unit tests pass.
- [x] Code view: syntax colors, line numbers, wrap, Diff ↔ Full unfolding, side-by-side; checked in the browser.
- [x] Panel frame: animated tabs, full mode, `Esc`, remembered width; page tests pass.
- [x] Files tab: explorer next to the document, fuzzy search, keyboard; tests pass.
- [x] Changes tab: all changed files in one scroll, viewed marks, change navigation; tests pass.
- [x] Comment on code: selected lines go to the message box; tests pass.
- [x] Todo, Tasks and Terminal in the new frame; existing behavior tests pass.
- [x] Status line: panel buttons and change count open the new tabs.
- [x] Docs, `MEMORY.md` and `web.md` updated; docs build passes.
- [x] All web and Python checks, quality gates and the bundle build pass.
- [x] Live check in dark, light and Prism, narrow window, reduced motion.
- [x] First opening shows its content at once instead of a 0.3 s placeholder; measured in the built app.
- [x] Read the whole change once more and rerun the checks. Fixed: changes in a subfolder workspace, lost quick jumps, inexact long jumps, reloading every diff on each write, side by side on narrow panels.
- [x] Verify the built app in a scratch server before the commit, with one live agent turn. Fixed: unwrapped lines scrolled sideways, color of linked lines in the diff, letters lost right after `/`.
