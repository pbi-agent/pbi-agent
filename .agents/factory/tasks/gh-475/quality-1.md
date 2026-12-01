findings: 2

### Code Quality Findings

1.
- `title: Extract foreground tracking out of BackgroundTaskManager into typed module`
- `severity: blocker`
- `file:line: src/pbi_agent/tools/background_tasks.py:431`
- `issue: The foreground registry, pruning and activity ticker push this file from 858 to 1061 lines, and shell.py:463 probes it with getattr/callable/isinstance and conditional `**extra` kwargs for fakes that do not exist.`
- `fix: Move foreground registry, pruning and ticker into a focused module the manager composes; have shell.py call that typed API directly, dropping getattr, isinstance and `extra` kwargs.`

2.
- `title: Move side-panel expand state into a dedicated hook`
- `severity: major`
- `file:line: webapp/src/components/session/SessionPage.tsx:292`
- `issue: The 2.3k-line SessionPage gains two coupled states, a render-phase setState reset (line 1729) and a resize effect, spreading one expand/restore state machine across distant parts of the component.`
- `fix: Extract `useExpandableSidePanel(visibleSidePanel)` returning `{ panelRef, expanded, toggle }`, owning stored size, reset-on-panel-change and resize, so SessionPage only wires it.`

### Overall Assessment

Behavior is sound, but the manager file crossing 1k lines with duck-typed shell coupling should be decomposed before landing.
