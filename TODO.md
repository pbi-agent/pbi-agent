# Scheduled tasks

- [x] Read the storage, session, CLI and web app code it plugs into.
- [x] Cron parser: five fields, names, aliases, next times, shortest gap; unit tests pass.
- [x] Storage: tables for tasks and runs, atomic claim, retention, cleared sessions; tests pass.
- [x] Scheduler and worker: checks every 5 minutes, one session per run, limits, stop, catch up; tests with a fake clock pass.
- [x] API: list, create, change, delete, run now, stop, history, preview, only for this workspace; tests pass.
- [x] Web page: list, form, history, session shortcut, link back, notifications; tests pass.
- [x] Sidebar: entry with a mark for new failures; scheduled sessions stay out of the chat list; tests pass.
- [x] CLI: list, show, create, update, delete, run, with guides; tests pass.
- [x] Creation from chat: the agent finds the command, asks first, and scheduled runs cannot create tasks; tests pass.
- [x] Docs, `MEMORY.md` and `web.md` updated; docs build passes.
- [x] All web and Python checks, quality gates and the bundle build pass.
- [x] Live check in a scratch server with real runs on schedule, in dark, light and on a phone width; proof saved.
- [x] Commit on `feat/scheduled-tasks`.
- [x] Generating API types no longer opens the real session database; checked with a scratch home.
- [!] Repair the real session database, which that script upgraded: needs the user's OK, it writes to real data.
