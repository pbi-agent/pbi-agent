## Summary
`explore_workspace` is absent at HEAD and `read_image` / group `read-image` (with `read`, `read_image` aliases) is live, exactly as issue #466 describes; the work is not already done or duplicated. The pre-removal tool (`1eefdd99^:src/pbi_agent/tools/explore_workspace.py`, 579 lines) can be restored almost verbatim and `codetool-explore==0.7.1` is still the latest release on PyPI, but a `git revert 1eefdd99` is not possible: 181 commits landed since and the tool runtime, prompt wording, CLI guides, webapp timeline and tests have all drifted. Two facts differ from the task text: this repo's `.agents` frontmatter no longer has any `allowed_tools` line (criterion 5 is already met), and the session image gallery is keyed on the tool name `read_image`, so a small webapp source change plus bundle rebuild is required.

## Findings

### What `1eefdd99` did (confirmed, `git show --stat 1eefdd99`: 90 files, +658 / -2871)
- Deleted `src/pbi_agent/tools/explore_workspace.py` (579), `src/pbi_agent/tools/workspace_filters.py` (234), `tests/test_explore_workspace_tool.py` (929, 37 tests); added `src/pbi_agent/tools/read_image.py` (47) and `tests/test_read_image.py` (147).
- `pyproject.toml`: removed `"codetool-explore==0.7.1"`; `uv.lock` lost the package block.
- `src/pbi_agent/tools/workspace_access.py`: removed `normalize_positive_int`, `MAX_LIMIT`, `iter_directory_entries`, `matches_glob`, `open_text_file`, `read_text_file` and encoding helpers (-180). At `1eefdd99^` only `normalize_positive_int` was used (by `explore_workspace.py:19,203,245,343`); the rest and all of `workspace_filters.py` had no importer anywhere in `src/` or `tests/` (`git grep` on `1eefdd99^`), so they were dead code and need not come back.
- `src/pbi_agent/tools/availability.py`: `"read": {"explore_workspace"}` became `"read-image": {"read_image"}`; added `BUILTIN_TOOL_CATEGORY_ALIASES` and `normalize_tool_categories()`.
- `src/pbi_agent/config.py`, `src/pbi_agent/agent/sub_agent_discovery.py`: call `normalize_tool_categories` before validation.
- `src/pbi_agent/agent/system_prompt.py`: removed `_READ_TOOL_NAMES`; skill catalog gate changed from `"explore_workspace" in active_names` to `"shell" in active_names`; added `_warn_skills_need_shell`; skill rule changed to `shell` / `cat <location>`; tool rule changed to "Use `shell` to read and search files".
- `src/pbi_agent/agent/tool_runtime.py`: removed `_uses_raw_text_output` (explore text results were sent to the model unwrapped); `src/pbi_agent/agent/tool_display.py`: removed the explore payload fallback.
- `src/pbi_agent/media.py`: added `_check_image_size` and a `stat()` size precheck in `load_workspace_image`.
- `src/pbi_agent/display/formatting.py`: replaced `format_explore_workspace_item` (+ helpers, -179) with `format_read_image_item`.
- Webapp: removed `ExploreWorkspaceToolResult` and explore labels/categories from `SessionTimeline.tsx` / `ToolResult.tsx`, deleted `ToolResult.test.tsx`, renamed the settings group `read` -> `read-image`; rebuilt the static bundle.
- Docs (`docs/tools.md`, `cli.md`, `model-profiles.md`, `session-commands.md`, `customization/*`), `README.md`, `AGENTS.md`, 20 `.agents` command/agent frontmatter lines, and about 20 test files.
- `b7848dbd`, `b9a8ec38`, `fae616a9` are all ancestors of `1eefdd99`, so `1eefdd99^` already contains them. `a9c3f5bd` (prompt compression) is after it.

### Drift since `1eefdd99` (181 commits) that blocks a straight revert
- `src/pbi_agent/tools/types.py:79-90` — `ToolResult` now has `output` (model-facing text) and `payload` (structured envelope); `output_json` is gone. `ToolSpec.render_output` exists (`types.py:27-30`). The old tests assert on `batch.results[0].output_json` (old test lines 431, 453, 909) and must be rewritten against `output` / `payload`.
- `src/pbi_agent/agent/tool_runtime.py:298-316` + `src/pbi_agent/tools/model_output.py:22-58` — every tool result is rendered to plain text by `render_tool_output`; `render_generic` passes strings through unchanged. The removed `_uses_raw_text_output` special case is therefore obsolete and must not be restored: the old handler returning `str` or `ToolOutput(result=<str>)` already reaches the model as raw text. The image summary dict renders as `path: ... / mime_type: ... / byte_count: N`, identical to `read_image` today. `{"error": msg}` with `is_error=True` renders as `error: msg`.
- `src/pbi_agent/agent/tool_display.py:68-82` — display now receives `result.payload` (`{"ok", "result"}`); the old explore fallback is unnecessary.
- `src/pbi_agent/tools/workspace_access.py:1-22` — only `resolve_safe_path` and `relative_workspace_path` remain, unchanged since `1eefdd99^` (`git diff --stat 1eefdd99 HEAD` shows no change). Outside-workspace path behavior (`b7848dbd`) is therefore preserved; `normalize_positive_int` (+ `MAX_LIMIT`) must be re-added or inlined.
- `src/pbi_agent/media.py:29-58` — unchanged since `1eefdd99`. The old `_handle_image_file` called `load_image_bytes(relative_workspace_path(...), target_path.read_bytes())` (reads the file, then checks the 20 MB limit); `read_image` uses `load_workspace_image` with the `stat()` precheck. `load_workspace_image` is still needed by `agent/session/commands.py:61`, `web/session/live_sessions.py:308`, `web/session/follow_ups.py:174`.
- `src/pbi_agent/agent/tool_runtime.py:170-185` — image attachment path is tool-agnostic (`ToolOutput.attachments` -> `input_image` items); no provider code names `read_image` (`rg read_image src/pbi_agent/providers` is empty). Restoring `ToolOutput(result=summary, attachments=[image])` attaches the same way (criterion 2, backend half).
- `webapp/src/components/session/SessionTimeline.tsx:1041` — the session image gallery (`inspectedImages`) only accepts tool name `read_image` and needs `result.path` + `result.mime_type`. At `1eefdd99^` the same function accepted `explore_workspace` too. Without a webapp change, images read by `explore_workspace` will not show in the gallery (criterion 2, frontend half). Also keyed on `read_image`: `SessionTimeline.tsx:455` (`KNOWN_TOOL_NAMES`), `:502` (label "Inspect image"), `:530` (category), `ToolResult.tsx:75` (`ReadImageToolResult`).
- `webapp/src/components/settings/ModelProfileModal.tsx:35` and `ModelProfilesSettingsSection.tsx:26` — settings UI lists group id `read-image` ("Read image"); pre-removal it was `read` / "Read" / "Read files and search workspace content.". `webapp/src/types.ts` and `api.ts` type `allowed_tools` as `string[] | null` and `src/pbi_agent/web/api/schemas/config.py:251-503` as `list[str] | None`: no enum, so no web API contract change (inferred from grep; no group literal in schemas or generated types).
- `src/pbi_agent/agent/system_prompt.py:125-129, 290-298, 345-351, 486-495, 542-552` — current compressed wording (`a9c3f5bd`) for the shell read rule, the skill gate on `shell`, `_warn_skills_need_shell`, and the `cat <location>` skill rule. The pre-removal wording (`1eefdd99^` lines 96-104: "Prefer file tools for file operations; use `shell` only for command execution.") cannot be pasted back; it has to be rewritten in the compressed style, as the issue assumes.
- `src/pbi_agent/tools/read_image.py:16-19` and `src/pbi_agent/tools/replace_in_file.py:20` — tool wording edited by `a9c3f5bd` ("read/search text with `shell`", "Use after reading the file"). The old `explore_workspace` `SPEC.description` / `prompt_usage` predate the compression.
- `src/pbi_agent/cli/guides/` — did not exist at `1eefdd99^` (added by `8989aaee`). `run.md:20`, `config.profiles.md:49`, `config.profiles.create.md:28,43`, `config.profiles.update.md:28,37,46` document `read-image` (alias `read`); `tests/cli/test_doc.py` guards guide drift. `src/pbi_agent/cli/parser.py:311,1151` help text already says `read`.
- `src/pbi_agent/config.py:284, 443, 482, 607-615, 749, 758` and `src/pbi_agent/agent/sub_agent_discovery.py:238-242` — alias normalization call sites to remove. `_normalize_command_allowed_tools` must keep the `ask_user` -> `ask-user` alias (`config.py:127-129`), which predates `1eefdd99`.
- `src/pbi_agent/config.py:2160-2185` — `_profile_from_payload` returns `None` on `ConfigError`. Once `read-image` is invalid, a saved profile in `~/.pbi-agent/config.json` that contains it is silently dropped on load, not reported. Since v0.51.0 the alias normalization rewrote `read` to `read-image` on every profile save (`config.py:443`), so such profiles are likely to exist for users (inferred). Sub-agent frontmatter with an invalid group is skipped with a warning (`sub_agent_discovery.py:246-254`); command frontmatter raises `CommandManifestError` (`config.py:756-765`); CLI `--allowed-tools` raises `ConfigError` (`config.py:285, 1729`).
- `.agents/agents/*.md`, `.agents/commands/*.md` — no `allowed_tools` frontmatter remains at HEAD (`git grep -n -E '^allowed_tools' HEAD -- .agents` is empty; removed by `a9616814` / `0cebf980`). Criterion 5 needs no frontmatter edit. Remaining `.agents` mentions are memory notes (`.agents/memory/tools.md:5,9`, `2026-11-10.md`, `2026-11-20.md:10`), which only the main agent edits; `.agents/skills/fastapi/references/streaming.md` matches are unrelated example code.
- `pyproject.toml:16` / `uv.lock` — only `codetool-shell==0.1.3` present. PyPI: `codetool-explore` latest is `0.7.1` (2026-06-30, not yanked, `requires_python >=3.12`, wheels for manylinux x86_64/aarch64, macOS x86_64/arm64, win amd64/arm64 + sdist), the same version and wheel set that `1eefdd99` removed from `uv.lock`. Installed into the scratchpad and probed with the repo's Python 3.12.16: `explore(pattern, root, target, regex, path_scope, glob, exclude, case, mode, context_lines, limit, cursor, backend, result_format, start_line)` and `ExploreError` match what the old module calls; `target="path"` and `target="read"` work.
- Dependency list drifted around the removed line (`uvicorn[standard]` -> `uvicorn` + `websockets`, `pywinpty` added, version `0.50.0` -> `0.67.0`), so `pyproject.toml` / `uv.lock` must be edited and re-locked with `uv`, not restored from the old blobs. `uv.lock` is at `revision = 5` (uv 0.13.10 locally).
- `src/pbi_agent/display/formatting.py:18,27,38,419-441,549-556,605` — console formatter for `read_image`. Explore console formatting is out of scope, so these are removed and the generic formatter applies; `tests/test_display_formatting.py` (8 refs) and `tests/test_console_display.py` (2) follow.
- Local Bun is `1.4.5`; CI pins `1.4.4` (`.github/workflows/tests.yml:28`). `AGENTS.md` requires the tracked bundle to be built with 1.4.4 (environment trap for the build stage).
- `task.md` says the tree is clean; `git status --short` shows ` M TODO.md` and the untracked task folder. `TODO.md` is not in task scope.

### Every current reference to `read_image` / `read-image` (HEAD, `rg -n -i 'read[_-]image'`)
Source:
- `src/pbi_agent/tools/read_image.py:11,17` (whole file goes)
- `src/pbi_agent/tools/registry.py:21,22` (+ `_ri_spec` registration at `:41`)
- `src/pbi_agent/tools/availability.py:19,26,28,29` (+ `normalize_tool_categories` `:33-45`, use at `:90`)
- `src/pbi_agent/display/formatting.py:18,27,38,419,549,550,605`
- `src/pbi_agent/cli/guides/run.md:20`; `config.profiles.md:49`; `config.profiles.create.md:28,43`; `config.profiles.update.md:28,37,46`
- `src/pbi_agent/web/static/app/assets/SettingsPage-CVpYT0Vr.js` (1), `SessionPage-BmlT1Qp9.js` (3) — built bundle, regenerated by `bun run web:build`

Webapp source:
- `webapp/src/components/session/SessionTimeline.tsx:455,502,530,1041`
- `webapp/src/components/session/ToolResult.tsx:75` (+ `ReadImageToolResult` definition)
- `webapp/src/components/settings/ModelProfileModal.tsx:35`
- `webapp/src/components/settings/ModelProfilesSettingsSection.tsx:26`

Docs and repo files:
- `docs/tools.md:8,25,53,56,66,87,241` (`## read_image` section)
- `docs/cli.md:155,161,203,210,377,454,468`
- `docs/model-profiles.md:46,73,85,86,93`
- `docs/customization/commands.md:54,84,134`; `sub-agents.md:59,116,135,156`; `instructions.md:21`
- `docs/session-commands.md:10,184`; `docs/providers.md:137`
- `docs/web-ui-working-items-grouping-plan.md:250,294,596` (planning doc)
- `docs/changelog/v0.51.0.md:12,17` (release history; should stay)
- `README.md:30`; `AGENTS.md:75` ("Core tools include ... `read_image`"); `MEMORY.md:27`
- Related wording without the literal name: `docs/customization/skills.md:50-51` (skills load with `shell` / `cat <location>`), `docs/tools.md:8` (text read through `shell`), `README.md:30`

Tests (file: match count):

```text
tests/test_read_image.py:16            (delete)
tests/test_openai_provider.py:18
tests/test_generic_provider.py:15
tests/test_web_serve.py:14
tests/test_internal_config.py:12
tests/test_session.py:12
tests/test_display_formatting.py:8
tests/test_github_copilot_provider.py:8
tests/test_system_prompt.py:8
tests/test_google_provider.py:7
tests/test_tool_registry.py:7
tests/test_provider_factory.py:4
tests/test_anthropic_provider.py:3
tests/test_console_display.py:2
tests/test_sub_agent_discovery.py:2
tests/test_xai_provider.py:2
tests/test_frontmatter.py:1
tests/test_project_skills.py:1
tests/test_skill_discovery.py:1
webapp/src/components/session/SessionTimeline.test.tsx:39
webapp/src/components/settings/SettingsPage.test.tsx:9
webapp/src/sessionTimelineProjection.test.ts:5
webapp/src/components/session/SessionPage.test.tsx:2
webapp/src/hooks/useLiveSessionEvents.test.tsx:1
```

Not project references: `.agents/skills/fastapi/references/streaming.md:71-105` (FastAPI example function), `.agents/factory/tasks/gh-449/build.md:85` (closed task record), `.agents/memory/*` (main-agent memory).

## Reproduction
Not a bug; current-state evidence at HEAD `9d31a63d`:

```text
$ uv run python3 -c "<registry / availability / config probe>"
['apply_patch', 'ask_user', 'background_task', 'read_image', 'read_web_url', 'replace_in_file', 'shell', 'sub_agent', 'web_search', 'write_file']
['read-image', 'shell', 'sub-agent', 'web', 'write']
normalize_tool_categories(("read","read_image","read-image")) -> ('read-image',)
validate_allowed_tools(("read-image",)) -> accepted
validate_allowed_tools(("read",)) without normalize -> --allowed-tools has unknown tools: read. Allowed tools: read-image, shell, sub-agent, web, write.
import codetool_explore -> ModuleNotFoundError No module named 'codetool_explore'

$ ls src/pbi_agent/tools/explore_workspace.py tests/test_explore_workspace_tool.py
ls: cannot access 'src/pbi_agent/tools/explore_workspace.py': No such file or directory
ls: cannot access 'tests/test_explore_workspace_tool.py': No such file or directory

$ git grep -n -E '^allowed_tools' HEAD -- .agents
(no output)

PyPI codetool-explore: 0.5.0, 0.6.0, 0.7.0, 0.7.1 (latest, 2026-06-30, 7 files, not yanked)
bun --version -> 1.4.5 (CI pin 1.4.4)
```

## Unknowns
- Saved profiles containing `read-image` are silently dropped at load (`config.py:2183-2185`) once the group is invalid, while the issue asks for "a clear validation error" and rules out migration. Whether silent drop on load is acceptable or load should surface the error — needs human (can be answered at the triage gate; it does not block planning the rest).
- Image read size check: restore the old read-then-check (`load_image_bytes`) verbatim, or keep the `stat()` precheck added in `1eefdd99` (`load_workspace_image` / `_check_image_size`). Planner can settle; keeping the precheck is the safer reading of "attaches the same way `read_image` did" (inferred).
- Webapp scope: gallery support needs `explore_workspace` in `inspectedImages`. Whether per-target labels ("Read" / "List" / "Inspect image", category read vs search) count as the out-of-scope "custom rendering" or as minimal generic support — planner / plan gate.
- Exact compressed wording for the restored `SPEC.description`, `prompt_usage`, the shell-vs-file-tools rule and the skill-loading rule (issue only says "current compressed style") — planner / plan gate.
- Whether the shell `prompt_usage` and docs should still describe reading text through `shell` as an alternative once `explore_workspace` is back — planner.
- `docs/web-ui-working-items-grouping-plan.md` (planning doc mentioning both tools) and `docs/changelog/v0.51.0.md` (history): update or leave — planner; leaving the changelog is the convention (inferred).
- `AGENTS.md:75` and `.agents/memory/tools.md` / `MEMORY.md:27` name `read_image`; `AGENTS.md` is a factory-design file and memory is main-agent only — conductor to handle.
- Local Bun 1.4.5 vs CI-pinned 1.4.4 for the bundle rebuild — build stage must obtain 1.4.4; not verified that it is available locally.

## Scope estimate
- Surfaces: python (tools, agent prompt/runtime-adjacent, config, display), dependencies (`pyproject.toml`, `uv.lock`), frontend (webapp source + tracked bundle), docs, CLI guides, repo instruction files.
- Likely files or areas: `src/pbi_agent/tools/{explore_workspace.py (new), read_image.py (delete), registry.py, availability.py, workspace_access.py, replace_in_file.py}`, `src/pbi_agent/agent/{system_prompt.py, sub_agent_discovery.py}`, `src/pbi_agent/config.py`, `src/pbi_agent/display/formatting.py`, possibly `src/pbi_agent/media.py`, `src/pbi_agent/cli/guides/{run,config.profiles,config.profiles.create,config.profiles.update}.md`, `pyproject.toml`, `uv.lock`, `webapp/src/components/session/{SessionTimeline.tsx,ToolResult.tsx}`, `webapp/src/components/settings/{ModelProfileModal.tsx,ModelProfilesSettingsSection.tsx}`, `src/pbi_agent/web/static/app/**`, `docs/{tools,cli,model-profiles,session-commands,providers}.md`, `docs/customization/{commands,sub-agents,instructions,skills}.md`, `README.md`, `AGENTS.md`, and tests: `tests/test_explore_workspace_tool.py` (restore, adapt to `output`/`payload`), `tests/test_read_image.py` (delete), the 17 other Python test files and 5 webapp test files listed above.
- Size: about 55-65 files; roughly 1,500-2,000 added and 600-900 removed lines excluding the rebuilt bundle (tool 580 + tests about 930 are the bulk).

## Risk and profile
- risk: high — dependencies (`pyproject.toml`, `uv.lock`); `src/pbi_agent/tools/workspace_access.py` touched (re-adding `normalize_positive_int`) and a file tool that reads outside the workspace is restored; factory design (`AGENTS.md`); diff far over 15 files / 500 lines; one unknown left for a human. Not hit: `src/pbi_agent/providers/` (tests only), web API schemas/routes, `webapp/src/api.ts` / `types.ts`, session DB (all inferred from grep).
- profile: keep `build` — restores a capability, removes a tool, renames a group, re-adds a dependency.

## Verdict
triage: proceed — tool source, tests and dependency are recoverable and all drift is mapped; the one human question (silent drop of saved `read-image` profiles) can be answered at the approve gate.
