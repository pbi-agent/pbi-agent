# Plan: restore `explore_workspace`, remove `read_image` (gh-466)

plan: ready

## Summary
- Restore `src/pbi_agent/tools/explore_workspace.py` from `1eefdd99^` (already contains `b7848dbd`, `b9a8ec38`, `fae616a9`) with three small adaptations to the current runtime; re-add `codetool-explore==0.7.1`.
- Delete `read_image` (tool, console formatter, web card, tests). Group `read-image` becomes `read` = `{explore_workspace}`; alias normalization is deleted, so `read-image` / `read_image` fail the existing unknown-tool validation.
- Skill catalog is gated on `explore_workspace` again; the missing-shell warning is deleted.
- Webapp: only what the image gallery and settings need. Docs, CLI guides, `README.md`, `AGENTS.md:75` updated.
- Not a revert: no `git revert` / `git checkout 1eefdd99^ -- <file>` on files that drifted. Only two blobs are taken from history: the tool module and its test file.

## Interface changes
- Tool `explore_workspace` (args `pattern`, `root`, `target`, `regex`, `path_scope`, `glob`, `exclude`, `mode`, `context_lines`, `limit`, `cursor`, `start_line`) registered; tool `read_image` gone.
- `allowed_tools` groups: `read`, `write`, `web`, `sub-agent`, `shell` (+ command-only `ask-user`, alias `ask_user` kept). `read-image`, `read_image` invalid.
- `pbi_agent.tools.availability`: `BUILTIN_TOOL_CATEGORY_ALIASES` and `normalize_tool_categories` removed.
- `pbi_agent.display.formatting`: `format_read_image_item` removed (and from `__all__`).
- No web API schema/route change, no `webapp/src/api.ts` / `types.ts` change, no config loader change, no provider code change.

## Decisions (triage unknowns marked for the planner)
1. **Image size check**: keep the `stat()` precheck. `_handle_image_file` calls `load_workspace_image(workspace_root, str(target_path))` (shared owner in `media.py`) and no longer reads bytes itself. Same label (`relative_workspace_path` of the resolved path), same summary dict, same errors as `read_image`; `media.py` is not edited. Why: criterion 2 says "the same way `read_image` did", and it avoids reading a >20 MB file into memory.
2. **`normalize_positive_int`**: define it as a private helper inside `explore_workspace.py` (verbatim body, `upper_bound` default `MAX_LIMIT`). `workspace_access.py` stays untouched (only one caller; keeps the confinement file out of the diff). `workspace_filters.py` and the other removed `workspace_access` helpers were dead code and stay deleted.
3. **Raw text output**: do not restore `_uses_raw_text_output` or the `tool_display` explore fallback. `render_generic` already passes strings through; `tool_runtime.py` and `tool_display.py` are not edited.
4. **Tool wording**: restore `SPEC.description`, `prompt_usage` and `parameters_schema` verbatim from `1eefdd99^`. They are already terse (written by `fae616a9`/`b9a8ec38`) and the restored tests assert on them. Only the system-prompt rules are rewritten (exact strings below).
5. **Shell as a read alternative**: `shell` `SPEC` is not edited (it says nothing about reading). The system prompt points at `explore_workspace` when it is active and keeps today's "Use `shell` to read/search files" rule only when `read` is disabled and `shell` is on. Docs say the same in one sentence.
6. **Webapp scope**: one static label (`explore_workspace: "Explore"`), one static category (`read`, taking the `read_image` slot). No per-target labels/categories, no explore-specific subtitle, no explore card: `ToolResult` falls to `GenericToolResult`. `toolSubtitle` already falls back to `args.pattern`; unchanged.
7. **Old sessions**: saved timelines that contain `read_image` entries render with the generic card and no longer feed the gallery. No compatibility branch (repo rule: no shims unless asked).
8. **Console**: remove the `read_image` formatter and style entries; `explore_workspace` uses `format_generic_function_item`. No explore style/icon entries.
9. **`docs/web-ui-working-items-grouping-plan.md`**: published page; drop only the `read_image` mentions (lines 250, 294, 596), keep its `explore_workspace` rows. **`docs/changelog/v0.51.0.md`**: leave (history).
10. **Skills without `read`**: omitted silently, as before `1eefdd99` (no new warning of any kind).
11. **Saved profiles** (human decision): no change in `_profile_from_payload`; a saved profile listing `read-image` is dropped on load. One test documents it.

## Group 1 — Python: dependency, tool, groups, prompt, console
Files: `pyproject.toml`, `uv.lock`, `src/pbi_agent/tools/{explore_workspace.py (new), read_image.py (delete), registry.py, availability.py}`, `src/pbi_agent/config.py`, `src/pbi_agent/agent/{sub_agent_discovery.py, system_prompt.py}`, `src/pbi_agent/display/formatting.py`, Python tests.

Dependency
- Add `"codetool-explore==0.7.1",` right after the `codetool-shell` line in `pyproject.toml`, then `uv lock` and `uv sync`. Do not restore old `uv.lock` blobs. Expect only the `codetool-explore` package block and the `pbi-agent` dependency lists to change in `uv.lock`; anything else changing is a stop-and-report.

Tool
- `git show 1eefdd99^:src/pbi_agent/tools/explore_workspace.py > src/pbi_agent/tools/explore_workspace.py`, then:
  - import only `relative_workspace_path`, `resolve_safe_path` from `workspace_access`; add private `normalize_positive_int` (decision 2);
  - import `detect_image_mime_type`, `load_workspace_image` from `pbi_agent.media` (drop `load_image_bytes`); `_handle_image_file` per decision 1;
  - nothing else changes (handler return types `ToolOutput | str`, error shape `ToolOutput(result={"error": msg}, is_error=True)`, recovery `display_metadata`/`trace_metadata`).
- `registry.py`: replace the `read_image` import/registration with `explore_workspace` in the same position (after `write_file`).
- Delete `src/pbi_agent/tools/read_image.py`.

Groups and validation
- `availability.py`: `"read": frozenset({"explore_workspace"})`; delete `BUILTIN_TOOL_CATEGORY_ALIASES` and `normalize_tool_categories`; `enabled_builtin_tool_names` iterates `allowed_tools` directly.
- `config.py`: drop the import and the two `self.allowed_tools = normalize_tool_categories(...)` lines (`Settings.validate`, `ModelProfileConfig.validate`); `_normalize_command_allowed_tools` returns `tuple(COMMAND_ALLOWED_TOOL_ALIASES.get(n, n) for n in allowed_tools)` (pre-`1eefdd99` form; `ask_user` alias stays).
- `sub_agent_discovery.py`: back to `allowed_tools = parse_csv_setting(metadata.get("allowed_tools"))`.
- Resulting error (existing `_validate_allowed_tools`, unchanged), e.g.:

```text
--allowed-tools has unknown tools: read-image. Allowed tools: read, shell, sub-agent, web, write.
```

System prompt (`system_prompt.py`)
- Re-add `_READ_TOOL_NAMES = frozenset({"explore_workspace"})`.
- `_tool_usage_rules`, rule line only when `shell` is active:
  - `explore_workspace` active: ``Read/search files with `explore_workspace`, not `shell` `` + (``; prefer file edit tools for changes`` when a write tool is active) + `.`
  - otherwise: current text unchanged (``Use `shell` to read/search files`` + same suffix).
- Skill rule line becomes: ``- Before applying matched skill, load its SKILL.md with `explore_workspace` target="read" from listed location.``
- `get_system_prompt` and `get_sub_agent_system_prompt`: gate `_append_available_skills` on `"explore_workspace" in active_names`; delete both `else:` branches and `_warn_skills_need_shell`.
- `replace_in_file.py` wording ("Use after reading the file") stays.

Console (`display/formatting.py`)
- Remove `read_image` / `read-image` from `TOOL_STYLE_MAP`, `TOOL_ICONS`, `TOOL_BORDER_STYLES`; delete `format_read_image_item`, its `route_function_result` branch and `__all__` entry. Check `console_display.py` for any `read_image` summary branch and remove it the same way.

Tests (Python)
- Restore `tests/test_explore_workspace_tool.py` from `1eefdd99^` (37 tests) and adapt:
  - `output_json` → `output` in the three runtime tests; the error test asserts `results[0].output == "error: invalid regex: unterminated character set at position 0"` and `results[0].payload == {"ok": False, "result": {"error": "invalid regex: ..."}}`;
  - keep the tracer-metadata assertion, adjusting only if the current `_log_tool_call` metadata has extra keys;
  - port the image cases from `tests/test_read_image.py` as `explore_workspace` `target="read"` tests: attachment + summary, MIME from content not extension, parametrized formats png/jpg/jpeg/webp/heic/heif, image outside the workspace (absolute pattern), oversized file rejected before `read_bytes` (monkeypatch `Path.read_bytes` to fail), error cases (missing file, unsupported content);
  - add a runtime test: image read through `execute_tool_calls` gives `results[0].attachments` (1 image) and `output == "path: ...\nmime_type: image/png\nbyte_count: N"`.
- Delete `tests/test_read_image.py`. Move its group tests:
  - `tests/test_tool_registry.py`: `BUILTIN_TOOL_CATEGORIES["read"] == {"explore_workspace"}`, `"read-image" not in BUILTIN_TOOL_CATEGORIES`, `allowed_tools=("read",)` leaves `explore_workspace` enabled and it is excluded when `read` is absent; registered-name list has `explore_workspace`, not `read_image`; no spec from `get_tool_specs()` is named `read_image`.
  - `tests/test_internal_config.py`: parametrize `["read-image", "read_image"]` × four entry points, each asserting the message contains `unknown tools: <name>` and `Allowed tools: read,`: `Settings(...).validate()` (`--allowed-tools`), `ModelProfileConfig.validate()` ("Model profile tool availability"), command frontmatter (`CommandManifestError`, "Command tool availability"), plus `tests/test_sub_agent_discovery.py`: agent with `allowed_tools: read-image` is skipped and the warning names the unknown tool. One more test: a config file whose saved profile has `allowed_tools: ["read-image"]` loads without that profile and without raising (human decision).
- `tests/test_system_prompt.py`: replace `test_scoped_skills_without_shell_warn_and_are_omitted` with (a) `allowed_tools=("read",)` + `visible_skill_names=("fastapi",)` → `<available_skills>` present, the new skill rule line present, `capsys.readouterr().err == ""`; (b) `allowed_tools=("shell",)` → no catalog and empty stderr; same pair for `get_sub_agent_system_prompt`. Update the rule-line assertions (three variants above) and the `"Use `read_image`"` assertions to `"Use `explore_workspace`"`.
- Mechanical renames in the remaining files (group `read-image` → `read`; tool name `read_image` → `explore_workspace`, with arguments `{"path": X}` → `{"pattern": X, "target": "read"}` where a call is built): `test_openai_provider`, `test_generic_provider`, `test_github_copilot_provider`, `test_google_provider`, `test_anthropic_provider`, `test_xai_provider`, `test_provider_factory`, `test_session`, `test_web_serve`, `test_frontmatter`, `test_project_skills`, `test_skill_discovery`, `test_sub_agent_discovery`, `test_internal_config`. `test_display_formatting.py` / `test_console_display.py`: delete the `read_image`-specific tests; add one asserting `route_function_result("explore_workspace", ...)` uses the generic formatter and class `tool-call-generic`.
- Any test that relied on alias normalization or on de-duplication by `normalize_tool_categories` is deleted, not rewritten.

Checks for group 1
```text
uv run ruff check .
uv run ruff format --check .
uv run basedpyright
uv run pytest tests/test_explore_workspace_tool.py tests/test_tool_registry.py tests/test_internal_config.py tests/test_system_prompt.py tests/test_sub_agent_discovery.py
uv run pytest
rg -n -i "read[_-]image|normalize_tool_categories" src/pbi_agent --glob '!web/static/**' --glob '!cli/guides/**'   # expect no output
```

## Group 2 — CLI guides, docs, repo instruction files
Files: `src/pbi_agent/cli/guides/{run,config.profiles,config.profiles.create,config.profiles.update}.md`, `docs/**`, `README.md`, `AGENTS.md`.

- CLI guides: every `read-image` (and "alias `read`" / `read-image`/`read`) becomes plain `read`; examples use `--allowed-tools read,web` etc. `parser.py` help already says `read`; do not edit it.
- Docs: use `git show 1eefdd99 -- docs README.md` as the checklist and reverse every hunk by hand into the current text (do not paste old paragraphs over newer wording):
  - `docs/tools.md`: intro (text read/search and image view through `explore_workspace`; `shell` is the fallback when `read` is disabled), group table `read` → `explore_workspace`, `--allowed-tools` examples, tool table row, and the `## explore_workspace` section (parameter table, content/read/list/image examples, output-format list, tip, skill-loading sentence). Fix the stale format sentence: PNG, JPEG, WEBP, HEIC, HEIF, detected from content, 20 MB; paths outside the workspace allowed; successful text results reach the model as plain text.
  - `docs/cli.md` (lines 155, 161, 203, 210, 377, 454, and the image table header at 468 → `` `explore_workspace` image read ``), `docs/model-profiles.md`, `docs/session-commands.md` (10, 156, 184-188: back to `read,...` examples), `docs/providers.md:137`, `docs/customization/commands.md` (54, 84, 115-116, 134), `sub-agents.md` (59, 116, 135, 156, 171), `instructions.md:21`, `skills.md:50-51` (load with `explore_workspace` `target: "read"`; skills need the `read` group; no warning text), `docs/web-ui-working-items-grouping-plan.md` (decision 9).
  - Leave `docs/changelog/v0.51.0.md`. Do not add a changelog page (release stage owns it).
- `README.md:30`: text read/search/list and image view through `explore_workspace` (`codetool-explore`, compact output); shell output wording stays.
- `AGENTS.md:75` (factory-design file, build item): "Core tools include `apply_patch`, `shell`, `sub_agent`, `explore_workspace`, and `read_web_url`." No other `AGENTS.md` line changes.
- Any Python fence added to a `.md`: run `uv run ruff format <file>`; use `json`/`text` fences for tool-argument examples.

Checks for group 2
```text
uv run pytest tests/cli/test_doc.py
uv run ruff format --check .
bun run docs:build
rg -n -i "read[_-]image" docs README.md AGENTS.md src/pbi_agent/cli/guides --glob '!docs/changelog/**'   # expect no output
```

## Group 3 — Webapp and tracked bundle
Files: `webapp/src/components/session/{SessionTimeline.tsx, ToolResult.tsx}`, `webapp/src/components/settings/{ModelProfileModal.tsx, ModelProfilesSettingsSection.tsx}`, their tests, `src/pbi_agent/web/static/app/**`.

- `SessionTimeline.tsx`: in `KNOWN_TOOL_NAMES`, `friendlyToolName` labels (`explore_workspace: "Explore"`), `categorizeTool` (`read` list) and `inspectedImages` (`name !== "explore_workspace"`), replace `read_image` with `explore_workspace`. Gallery condition stays `result.path` + `result.mime_type` (text results are strings, so only image reads qualify).
- `ToolResult.tsx`: delete `ReadImageToolResult` and its branch; remove imports/helpers that become unused.
- Settings: option `{ id: "read", label: "Read", description: "Read files, search workspace content, and view images." }`; label map key `read: "Read"`.
- Tests: `SessionTimeline.test.tsx` gallery tests use label/tool name `explore_workspace`, arguments `{ pattern, target: "read" }`, result `{ path, mime_type, byte_count }`; add one case that an `explore_workspace` text result (string `result`) adds no gallery image; drop the `read_image` card assertions ("Inspect image", "Ready for model context") or point them at the generic card. Rename fixtures in `SettingsPage.test.tsx` (`read-image` → `read`, "Read image" → "Read"), `sessionTimelineProjection.test.ts`, `SessionPage.test.tsx`, `useLiveSessionEvents.test.tsx`.
- Bundle: rebuild with Bun 1.4.4 and commit-ready output in `src/pbi_agent/web/static/app`:

```text
bunx bun@1.4.4 --version            # must print 1.4.4
bunx bun@1.4.4 run web:build
```
  If the inner `bun --bun vite build` resolves to the local 1.4.5, run `bunx bun@1.4.4 --bun vite build --config webapp/vite.config.ts` instead. If 1.4.4 cannot be obtained, stop and report blocked; do not ship a 1.4.5 build.

Checks for group 3
```text
bun run test:web
bun run lint
bun run typecheck
bunx bun@1.4.4 run web:build
git status --short src/pbi_agent/web/static/app      # changed chunks present, no stale files
rg -n -i "read[_-]image" webapp/src src/pbi_agent/web/static/app   # expect no output
```

## Group 4 — Full validation and live check
```text
uv run ruff check .
uv run ruff format --check .
uv run basedpyright
uv run pytest            # if only test_lost_manager_lease_rejects_new_live_sessions fails: rerun it alone once, rerun suite once, record both
bun run test:web
bun run lint
bun run typecheck
bunx bun@1.4.4 run web:build && git diff --stat -- src/pbi_agent/web/static/app   # second build: no further change
bun run docs:build
uv build
rg -n -i "read[_-]image" . --glob '!docs/changelog/**' --glob '!.agents/**' --glob '!MEMORY.md' --glob '!node_modules/**' --glob '!.git/**'   # expect no output
```

Live check (`verify` skill, scratch DB + fixture workspace, tiny prompts, record port/PID and stop the server):
- Fixture `$S/ws`: `notes.txt` (20+ lines, one unique word), `src/app_module.py`, `shot.png` (small real PNG), `.agents/skills/demo/SKILL.md`, `.agents/commands/ro.md` with `allowed_tools: read` and `skills: demo`.
- CLI, no tokens: `uv run pbi-agent run --allowed-tools read-image --prompt x` exits non-zero with the "unknown tools: read-image" message; `uv run pbi-agent run --doc` and `config profiles create --doc` show `read`.
- CLI, one turn: `uv run pbi-agent run --allowed-tools read --prompt "<search the word, find app_module by partial name, list ., read notes.txt lines 5-10, describe shot.png>"`; confirm from the session DB (`observability_events.tool_name`) five `explore_workspace` calls (content, path, list, read, image) and no `shell` / `read_image`.
- Web: scratch server, one turn asking to view `shot.png`; gallery thumbnail appears under the work run and opens full screen; the tool row shows "Explore"; Settings → model profile dialog lists "Read" and no "Read image".
- Web: run `/ro` (read-only command, no shell) asking to apply skill `demo`; the model reads `SKILL.md` with `explore_workspace` `target: "read"`; server log has no "skills need `shell`" warning.

## Acceptance map
| # | Criterion | Proof |
| --- | --- | --- |
| 1 | Five operations, args/defaults/limits/cursors/outside paths as before | Restored `tests/test_explore_workspace_tool.py` (schema, content, regex+context, path, list, read window, multi-root, outside-workspace root and pattern, cursors, missing-list recovery); live CLI turn |
| 2 | Image attaches like `read_image`; shows in gallery | Ported image tests + runtime attachment test (backend); `SessionTimeline.test.tsx` gallery tests (frontend); live web check |
| 3 | `read` enables tool; `read-image`/`read_image` rejected | `test_tool_registry.py` group tests; parametrized rejection tests in `test_internal_config.py` (CLI settings, profile, command) and `test_sub_agent_discovery.py`; saved-profile drop test; live CLI error |
| 4 | No `read_image` registered or advertised | Registry test; `test_system_prompt.py`; provider tests with renamed tool; `tests/cli/test_doc.py`; `SettingsPage.test.tsx`; the `rg` sweeps (recorded) |
| 5 | `.agents` frontmatter uses `read` and validates | Already true (no `allowed_tools` lines). Recorded verification: `git grep -n -E '^allowed_tools' -- .agents` empty, plus `uv run pbi-agent commands list` and `uv run pbi-agent agents list` succeed without warnings |
| 6 | Skill without shell loads SKILL.md; no warning | New `test_system_prompt.py` cases (main and sub-agent); live `/ro` check |
| 7 | Tests and repo checks pass, bundle rebuilt | Group 4 list |
| profile `acceptance_tests` | each criterion mapped | this table |
| profile `docs` | docs updated, build passes | Group 2, `bun run docs:build` |

Mirror-content guards (both directions): CLI guides ↔ parser are covered by `tests/cli/test_doc.py` (undocumented options and stale flags). The docs group table ↔ `BUILTIN_TOOL_CATEGORIES` and the `docs/tools.md` parameter table ↔ `SPEC.parameters_schema` have no automated guard today; add one small test in `tests/test_explore_workspace_tool.py` that parses the `## explore_workspace` parameter table in `docs/tools.md` and asserts its names equal `SPEC.parameters_schema["properties"]` keys (covers both directions). The group table is verified by the `rg` sweep only (recorded, not automated).

## Assumptions
- "As it was" = `1eefdd99^` behaviour; the only intended behaviour difference is the earlier (pre-read) size rejection for oversized images.
- Silent omission of skills when `read` is disabled is the restored behaviour and is acceptable (issue asks only to drop the shell warning).
- Static "Explore" label and `read` category are within "only what the gallery needs"; the generic card shows arguments and the plain-text result.
- `codetool-explore==0.7.1` wheels cover the CI matrix (same set that was locked before `1eefdd99`); `uv lock` needs network.
- Expected size: about 55-65 files; risk stays high (dependencies, `AGENTS.md`, diff size). `workspace_access.py`, `media.py`, providers, web API and session DB are not touched.

## Notes for the conductor (not build items)
- Memory to update after build: `.agents/memory/tools.md` lines 5 and 9 (read/search entry, `allowed_tools` groups), `MEMORY.md:27`, `.agents/memory/runtime.md` (skill catalog gate). Candidate note: "`read` group = `explore_workspace` (text + image, not workspace-confined, stat size precheck via `load_workspace_image`); no aliases; saved profiles with `read-image` drop silently on load (human decision 2026-11-28)."
- Release note material: breaking rename `read-image` → `read`; users must edit saved profiles/commands/agents that list `read-image`.
- `git status` shows ` M TODO.md` from before this task; not in scope.
