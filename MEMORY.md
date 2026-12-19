# MEMORY.md

Index of durable project memory, preloaded into every main-agent session (first 200 lines / 25 KB only). Keep it short: goal, top rules, open follow-ups, links. Details live in `.agents/memory/*.md`. Conventions already in `AGENTS.md` or config are not repeated here.

Entry shape: rule/fact — why/evidence — `[verified YYYY-MM-DD]` or `[unverified]`. Untagged entries predate this convention (migrated 2026-11-07).

## Current Focus
- Memory redesign (2026-11-07): index + topic pages, capped injection; memory rules and session-DB query guidance live only in `AGENTS.md`, never in the system prompt code (user decision). [verified 2026-11-07]

## Top Rules
- No migrations or backward-compat shims unless asked.
- Report skipped, hung, or broken checks instead of claiming green.
- `web:build` must run `bun --bun vite build`; Node-run Vite changes chunk hashes → CI static-asset drift. See `tooling.md`.
- Never rerun an old-SHA release; PyPI CDN lags, verify instead of republishing. See `tooling.md`.
- ChatGPT/Copilot: never replay `reasoning_text`+`reasoning_opaque` on tool-call messages (422). See `providers.md`.

## Open Follow-Ups
- Follow-ups: post-delivery interrupt removes the accepted live user item; accepted steers should stay. (`web.md`)
- ChatGPT continuation: live-unverified recovered-ID reuse, delayed/encrypted-reasoning recovery, proactive replay. (`providers.md`)
- Packaging: transitive security minima are lock-only, not in published runtime metadata. (`tooling.md`)
- Unverified on real hosts: Windows self-update path; Linux GUI browser launch; NeMo-Speech.cpp STT on Windows x64/arm64 and Linux. (`tooling.md`)
- Background tasks: Windows `tty` (ConPTY) unsupported; 46 catalog entries lack `context_window` (user adds them); single-turn end-of-turn wait has no time cap and wake turns are not persisted (open design calls). (`tools.md`)
- Web tests flaky under load: `SessionPage.test.tsx` "jumps to the linked line..." and one unhandled error, 2 of 6 full runs during gh-473, not reproduced after. [unverified]
- Composer: dark shell-mode border (`chart-4`, 2.57:1) is fainter than the raised idle border after gh-473. (`web.md`)
- Tests write to real `~/.pbi-agent/auth.json` (and a `sessions.db`): `tests/conftest.py` lacks `PBI_AGENT_AUTH_STORE_PATH` isolation. Until fixed run pytest with `HOME=<scratch>`. [verified 2026-11-28]

## Topic Pages
- `.agents/memory/tooling.md`: Ruff exceptions, tool pins, test hygiene, releases, upgrade, security.
- `.agents/memory/providers.md`: provider internals, Copilot, xAI, models/pricing, reasoning, OpenAI/ChatGPT, Google.
- `.agents/memory/tools.md`: shell, read_media, background shell, `allowed_tools`, patching, MCP.
- `.agents/memory/runtime.md`: prompt assembly, catalogs, sub-agents, commands, replay, hooks, sandbox/init, branding.
- `.agents/memory/web.md`: API contracts, web sessions, channels, events, timeline, UI quirks, composer, follow-ups.

- Prior implementation/validation notes: `.agents/memory/2026-12-02.md` (session `root_path`, `explore_workspace` comma-joined root error, v0.70.0 release), `.agents/memory/2026-12-01.md` (gh-473 composer border/`InputGroup` variant, gh-475 Background tasks panel + ticker-thread fix-forward, PR #478 test fix), `.agents/memory/2026-11-29.md` (gh-466 `explore_workspace` restore, factory intake merge + single release approval, gh-460 rejected, v0.68.0 release), `.agents/memory/2026-11-28.md` (Codex-inspired harness pass + live checks + review fixes, `strict: false` on Responses tools, ChatGPT-Codex developer-input system prompt, v0.67.0 release), `.agents/memory/2026-11-20.md` (workspace file links + line targets, web chat-interface prompt, prompt compression, multi-install dialogs, `/factory` pipeline + learn passes, #449 `--doc` guides, #450 table scroll, #455 tool-less requests, v0.66.0 release), `.agents/memory/2026-11-18.md` (Codex client version, GPT-6.2 pricing, Chat Completions content filtering, Windows upgrade assistant, v0.65.0 release), `.agents/memory/2026-11-13.md` (#149 trace timeline, composer skill tags/draft, headless-check recipe, Settings add-dialog scrolling, OpenAI/Claude pricing refresh + Claude ID dedup, trace token column, releases v0.57–v0.62), `.agents/memory/2026-11-12.md` (web terminal/ConPTY, local session titles, badge centering, session-title UI, #169 kits, releases v0.53–v0.56), `.agents/memory/2026-11-10.md` (includes #292 interrupt cleanup, #199 status dashboard, #344 questionnaire). [verified 2026-11-12]

## Daily Log

### 2026-12-18
- Shell-first core (`shell`, `read_media`, `sub_agent`); dedicated file tools remain for no-shell profiles. Standalone `pbi-task` and patch heredocs dispatch in `shell_commands.py`, not installed executables. OpenAI core definitions + usage rules 8366 → 2030 serialized bytes (not token counts). Pytest 2750 passed/11 skipped, web 967 passed on retry after known line-navigation flake, static checks and builds passed. [verified 2026-12-18]
- On-device STT switched from sherpa-onnx + k2-fsa ONNX to NVIDIA NeMo-Speech.cpp v0.3.1 + NVIDIA `parakeet-tdt-0.6b-v3.q8_0.gguf` (HF commit `541d1f99…`, immutable). Trigger: k2-fsa re-uploaded the unversioned model asset 2026-12-14 → checksum mismatch on every platform (Windows report). CLI options need separate values (`--model PATH`; `--model=PATH` exits 2); `--json` puts only the result on stdout; local model path never hits the network; builds ship `share/**/nemo-speech` dirs so `binary_path` matches files only. No Windows arm64 CPU build: arm64 maps to the x64 zip (emulation, untested). Linux build needs glibc ≥ 2.29. Old `sherpa-onnx-v2.0.1/` and `parakeet-tdt-0.6b-v3-int8/` dirs are left in users' `stt-model` (no migration). Measured macOS arm64: 10 s 0.66 s/0.83 GB, 34 s 0.7 s/1.0 GB, 5 min 8.5 s/3.2 GB (sherpa 14.8 s/4.4 GB). Live isolated download+transcribe OK; full pytest 2750 passed/11 skipped, ruff/format/basedpyright/docs clean. Not run on real Windows/Linux. [verified 2026-12-18]
- Bumped `CHATGPT_CODEX_VERSION` 0.170.0 → 0.179.0 (latest stable `rust-v0.179.0`); upstream originator + websocket beta header unchanged. Ruff + 55 chatgpt/codex/discovery tests green. [verified 2026-12-18]
- Added `gpt-6.3-astra` to `model_catalog.json` (8/40, cache_hit 0.4, both write slots = 30m write 10, matching existing GPT-6 convention). `-healthcare`/`-law` variants need no entries: prefix match hits same-priced base. Follow-up: `gpt-5.6-sol` → 5/30 (cached 0.5, write 6.25) and `gpt-6-rosalind` → 10/50 (cached 1, write 12.5) per doc; `gpt-5.6` alias left at 4/20 (not in doc). Tests in `test_usage_formatting.py` updated; 449 green. [verified 2026-12-18]
- Raw built-in names only; supersedes no-shell file fallbacks. Three core defaults, web and interactive tools opt-in. Shared 12k shell preview. Pytest 2636 passed/11 skipped, web 967 passed, static checks and builds passed. [verified 2026-12-18]
- Removed built-in patch handling and Lark. Only `pbi-task` is intercepted by shell; verified discovery with empty PATH. 588 focused tests, static checks and docs passed. [verified 2026-12-18]
- Chat Interactive mode alone controls `ask_user`, independent of profile and command lists. Pytest 2607 passed/11 skipped, web 967 passed, static checks and builds passed. [verified 2026-12-18]
- Fixed pbi-task list cards and quoted PTY executable paths. 115 focused Python + 969 web tests, static checks and pinned build passed. [verified 2026-12-18]
- PR #486: use an executable script instead of a renamed `/bin/pwd` symlink for quoted PTY paths after Linux CI failure. 12 local tests and static checks passed. [verified 2026-12-18]
- Shell preview builder strips ANSI on both streams before budgeting, including piped and background output. 123 focused tests and Python static checks passed. [verified 2026-12-18]
- Shell OSC sanitizer now handles BEL and ST without losing visible labels. 107 focused tests and Python static checks passed. [verified 2026-12-18]
- #488 / PR #489: web Interactive mode defaults on only for absent storage; old automatic false and explicit off are indistinguishable and preserved. Browser, 971 web tests, pytest after retry and CI passed. [verified 2026-12-18]
- Chat TODO dot follows the shared workspace Git query even while reading. 972 web tests, lint, typecheck and pinned build passed. [verified 2026-12-18]
- Queued follow-ups above composer; Chromium fixture stable at mobile/desktop widths. 972 web tests, lint, typecheck and pinned build passed. [verified 2026-12-18]
- Adaptive Git branch from shared tree poll; Chromium checked 390/900/1600px, 242 web backend tests passed. [verified 2026-12-18]
- Workspace Git polling skips ahead/behind counts; focused Git status test and Python static checks passed. [verified 2026-12-18]
- PR #492: regenerated workspace Git API types; 5 codegen and 973 web tests, lint, typecheck and pinned build passed without bundle drift. [verified 2026-12-18]
- Web and CLI generate local titles from unexpanded slash prompts with arguments; bare commands keep their names. 28 focused tests, Ruff and basedpyright passed. [verified 2026-12-18]
- Condensed AGENTS.md; corrected CLI paths, pytest isolation and web contract checks. Reference checks, Ruff formatting and diff checks passed. [verified 2026-12-18]
- v0.71.0 merged (#494); Release run 50378587772 published PyPI and GitHub, tag and notes verified. Pending-question refresh test failed once then passed alone and on full retry (2614 passed/11 skipped). [verified 2026-12-18]
- Settings → Kits uses the CLI plan with unsupported-file reporting. Live Chromium install of customize refreshed Skills. Official coding kit currently has 13 unsupported commands/agents. [verified 2026-12-18]
- Kits validates reviewed file and conflict fingerprints before writes, blocks no-op installs and renders unsupported items. 15 focused Python and 975 web tests, static checks and pinned build passed. [verified 2026-12-18]
- Kits now opens a lazy Add Kit catalog with preview. Settings tests, lint, typecheck and pinned build passed; 975/976 web tests passed, known line-navigation flake passed alone. [verified 2026-12-18]
- Background Stop matches shell Interrupt via destructive/xs Button and filled square. 20 panel tests, lint, typecheck and pinned build passed. [verified 2026-12-18]
- v0.72.0 merged (#498); Release run 50394930839 published PyPI and GitHub, tag and notes verified. Pytest 2616 passed/11 skipped. [verified 2026-12-18]
- Responsive pixel CLI welcome transferred to master; removed worktree and branch. Static checks passed; 245 server tests passed on retry after pending-question refresh failure. [verified 2026-12-18]
- v0.73.0 merged (#500); Release run 50398937765 published PyPI and GitHub, tag and notes verified. Pytest 2618 passed/11 skipped. [verified 2026-12-18]
