build: checks-pass

# Build gh-466: integration (group 4 of 4) and whole-task handoff

This pass covers plan.md "Group 4 — Full validation and live check" plus an integration review of the full working-tree diff from groups 1-3. The integration review found no leftovers or inconsistencies, so this group made **no source edits**. The only file written is this one.

## Task-scoped paths (whole task, all groups)
These two paths are excluded because they are not part of this task: `.agents/commands/factory.md` and `TODO.md`. Totals: 61 tracked files changed (+648 / -699), plus 9 new untracked files.

Added (untracked; must be `git add`ed at commit time):
- `src/pbi_agent/tools/explore_workspace.py`
- `tests/test_explore_workspace_tool.py`
- `src/pbi_agent/web/static/app/assets/BoardPage-AO592lJw.js`
- `src/pbi_agent/web/static/app/assets/DashboardPage-yrgZYOKY.js`
- `src/pbi_agent/web/static/app/assets/RunDetailModal-LUshUGY2.js`
- `src/pbi_agent/web/static/app/assets/SessionPage-HYidZhSA.js`
- `src/pbi_agent/web/static/app/assets/SettingsPage-Cknze2uh.js`
- `src/pbi_agent/web/static/app/assets/index-C4mJGgpv.js`
- `src/pbi_agent/web/static/app/assets/index-L3VV65vi.css`

Deleted:
- `src/pbi_agent/tools/read_image.py`
- `tests/test_read_image.py`
- `src/pbi_agent/web/static/app/assets/BoardPage-bEJDqA7M.js`
- `src/pbi_agent/web/static/app/assets/DashboardPage-DYMffkxf.js`
- `src/pbi_agent/web/static/app/assets/RunDetailModal-CKOdXPR5.js`
- `src/pbi_agent/web/static/app/assets/SessionPage-BmlT1Qp9.js`
- `src/pbi_agent/web/static/app/assets/SettingsPage-CVpYT0Vr.js`
- `src/pbi_agent/web/static/app/assets/index-DZy8K6tR.js`
- `src/pbi_agent/web/static/app/assets/index-DzLjULXY.css`

Modified:
- Dependency: `pyproject.toml`, `uv.lock`
- Python source:
  - `src/pbi_agent/tools/registry.py`, `src/pbi_agent/tools/availability.py`
  - `src/pbi_agent/config.py`
  - `src/pbi_agent/agent/sub_agent_discovery.py`, `src/pbi_agent/agent/system_prompt.py`
  - `src/pbi_agent/display/formatting.py`
- CLI guides (all under `src/pbi_agent/cli/guides/`): `run.md`, `config.profiles.md`, `config.profiles.create.md`, `config.profiles.update.md`
- Docs and repo files:
  - `docs/tools.md`, `docs/cli.md`, `docs/model-profiles.md`, `docs/providers.md`, `docs/session-commands.md`, `docs/web-ui-working-items-grouping-plan.md`
  - under `docs/customization/`: `commands.md`, `instructions.md`, `skills.md`, `sub-agents.md`
  - `README.md`, `AGENTS.md`
- Python tests (all under `tests/`):
  - providers: `test_anthropic_provider.py`, `test_generic_provider.py`, `test_github_copilot_provider.py`, `test_google_provider.py`, `test_openai_provider.py`, `test_xai_provider.py`, `test_provider_factory.py`
  - display: `test_console_display.py`, `test_display_formatting.py`
  - config, discovery and prompt: `test_frontmatter.py`, `test_internal_config.py`, `test_project_skills.py`, `test_skill_discovery.py`, `test_sub_agent_discovery.py`, `test_system_prompt.py`, `test_tool_registry.py`
  - session and web: `test_session.py`, `test_web_serve.py`
- Webapp source (all under `webapp/src/components/`): `session/SessionTimeline.tsx`, `session/ToolResult.tsx`, `settings/ModelProfileModal.tsx`, `settings/ModelProfilesSettingsSection.tsx`
- Webapp tests:
  - under `webapp/src/components/`: `session/SessionTimeline.test.tsx`, `session/SessionPage.test.tsx`, `settings/SettingsPage.test.tsx`
  - `webapp/src/hooks/useLiveSessionEvents.test.tsx`, `webapp/src/sessionTimelineProjection.test.ts`
- Bundle: `src/pbi_agent/web/static/app/index.html`

## What changed, by area (details in build-1/2/3.md)
- **Dependency**: added `codetool-explore==0.7.1`. The `uv.lock` diff only adds that package block and its entries in the `pbi-agent` dependency lists.
- **Tool**:
  - `explore_workspace.py` is the blob from `1eefdd99^` with three adaptations: imports from `media.py`, a private `_normalize_positive_int`, and image reads that go through `load_workspace_image` (`stat()` size check before reading).
  - `read_image` is deleted. The registry puts `explore_workspace` in the same slot.
- **Groups**:
  - The `read` group is `{explore_workspace}`. The alias table and `normalize_tool_categories` are deleted.
  - `read-image` and `read_image` now fail the existing unknown-tool validation for CLI values, profiles, commands and sub-agents.
  - Saved-profile loader: unchanged (human decision).
- **System prompt**:
  - With shell on, the rule reads ``Read/search files with `explore_workspace`, not `shell` `` when `read` is on, and ``Use `shell` to read/search files`` when it is off.
  - The skill catalog requires `explore_workspace`, and SKILL.md is loaded with `explore_workspace` `target="read"`.
  - `_warn_skills_need_shell` is deleted.
- **Console**: the `read_image` formatter and its style entries are removed. `explore_workspace` uses the generic formatter.
- **Docs and guides**:
  - `read` group and `explore_workspace` section in `docs/tools.md`, plus a mirror test that compares the docs parameter table with `SPEC.parameters_schema`.
  - All other docs, the CLI guides, README and `AGENTS.md:75` are updated.
  - `docs/changelog/v0.51.0.md` is left as history.
- **Webapp**:
  - The gallery, label ("Explore"), category and known tool names use `explore_workspace`.
  - `ReadImageToolResult` is removed.
  - The settings group is `read` / "Read".
  - The bundle was rebuilt with Bun 1.4.4.

## Integration review (this group)
I inspected the full diff across all groups:
- **Python**: the source diff matches the plan. There are no dangling imports: `Iterable` in `availability.py` is still used by other functions, and `_warn` in `system_prompt.py` is still used by the AGENTS.md loaders. ruff and basedpyright are clean.
- **Tool blob**: compared with `1eefdd99^`, `explore_workspace.py` differs in only 16 inserted and 9 deleted lines (the three planned adaptations).
- **Webapp**: source matches the plan. `KV_CLASSES`, `formatBytes` and `FileImageIcon` are removed along with the card, and nothing else references them.
- **Other files from the removal commit**: I checked every file in `1eefdd99 --stat`.
  - `tool_runtime.py`, `tool_display.py`, `workspace_access.py`, `media.py` and `workspace_filters.py` are intentionally not restored (plan decisions 1-3).
  - The `replace_in_file.py` wording ("Use after reading the file") stays (plan).
  - The `init_agents.py` change in that commit was only an apostrophe.
- **Repo `.agents` frontmatter**: no `allowed_tools` lines (`git grep` is empty), so nothing needs migrating.
- **Remaining `read_image` mentions outside the sweep scope, all intended**:
  - `MEMORY.md:27`, `.agents/memory/*` and older daily logs: conductor-owned memory.
  - `docs/changelog/v0.51.0.md`: history.
  - `.agents/skills/fastapi/references/streaming.md`: a user-code `read_image()` function in FastAPI examples, not related to this tool.
- **Not changed, flagged only**: `src/pbi_agent/tools/raw_output.py:89` says "Read it with shell" for the saved raw shell output, which lives in `~/.pbi-agent`. That notice exists only when `shell` is active and predates this task.

## Deviations from the plan
- **No real model turn.** No real provider credentials exist on this machine:
  - `~/.pbi-agent/config.json` is absent;
  - no `*_API_KEY` or `PBI_AGENT_*` environment variables are set;
  - `~/.pbi-agent/auth.json` holds only test-fixture tokens (see "Unrelated finding").

  Instead I drove the CLI and web turns with a scripted OpenAI-compatible Chat Completions mock that plays the model, configured as a `generic` provider. Everything except the LLM is real: CLI and web entry points, the agent loop, the `explore_workspace` execution, image attachment serialization, the session DB, the web UI and the bundle. Model behavior (whether a real model picks `explore_workspace` from the prompt) is therefore **not** verified live. The tool choices are scripted.
  - Mock script: `/tmp/claude-1000/-home-drod-workspace-pbi-agent/9d2e3922-30de-47dd-8150-12d954061712/scratchpad/live/mock_chat.py`
  - Request log: `/tmp/claude-1000/-home-drod-workspace-pbi-agent/9d2e3922-30de-47dd-8150-12d954061712/scratchpad/live/requests.jsonl`
- **Isolated state.** I used a fresh scratch session DB and scratch config/auth paths instead of a copy of the real DB. Nothing touched `~/.pbi-agent/sessions.db` or the default port.
- **`uv build`** wrote to a scratch `--out-dir`, not the repo `dist/`.
- **Command listing.** Command frontmatter with `allowed_tools: read-image` is skipped silently by `commands list`; this is the existing `list_command_configs` behavior of skipping any invalid manifest. The validation error itself was shown by calling `parse_command_markdown` directly (below), and it is unit-tested.

## Checks
Scratch outputs are in `/tmp/claude-1000/-home-drod-workspace-pbi-agent/9d2e3922-30de-47dd-8150-12d954061712/scratchpad/{ruff,fmt,pyright,pytest,testweb,lint,tc,docs}.txt`.

```text
$ uv run ruff check .
All checks passed!                                   exit 0
$ uv run ruff format --check .
604 files already formatted                          exit 0
$ uv run basedpyright
0 errors, 0 warnings, 0 notes                        exit 0
$ uv run pytest
2714 passed, 9 skipped in 78.95s                     exit 0   (known flaky test did not fail)
$ bun run test:web
Test Files  61 passed (61) / Tests  899 passed (899) exit 0
$ bun run lint
$ eslint webapp/src webapp/vite.config.ts            exit 0
$ bun run typecheck
$ tsc -p webapp/tsconfig.json --noEmit               exit 0
$ bun run docs:build
build complete in 4.64s.                             exit 0
$ bunx bun@1.4.4 --version
1.4.4
$ bunx bun@1.4.4 run web:build                       (second build)
only the existing >500 kB chunk-size warning         exit 0
sha256 of index.html + all assets, before/after: 25f52962dc2636ccd0889d9d9cfda5ee2e1bf24b5dc860a2b23a27f18d432713 (identical)
git status --short src/pbi_agent/web/static/app: unchanged from before the build (no further bundle diff)
$ uv build --out-dir <scratch>/dist
Successfully built pbi_agent-0.67.0.tar.gz and pbi_agent-0.67.0-py3-none-any.whl
wheel contains pbi_agent/tools/explore_workspace.py, no read_image.py; METADATA Requires-Dist: codetool-explore==0.7.1
$ rg -n -i "read[_-]image" . --glob '!docs/changelog/**' --glob '!.agents/**' --glob '!MEMORY.md' --glob '!node_modules/**' --glob '!.git/**'
hits only in tests that assert the removal/rejection:
  tests/test_explore_workspace_tool.py (7: local helper _read_image + image tests)
  tests/test_internal_config.py (9: rejection tests + saved-profile drop test)
  tests/test_sub_agent_discovery.py (2: rejection test)
  tests/test_tool_registry.py (6: "not registered" / "not a group" asserts)
no hits in src/, webapp/src, static bundle, docs (non-changelog), README, AGENTS.md, CLI guides
$ git grep -n -E '^allowed_tools' -- .agents
(no output, exit 1)
$ uv run pbi-agent commands list ; uv run pbi-agent agents list      (repo root)
both exit 0, stderr 0 bytes
```

## Live-check evidence
Setup:
- Scratch dir `L=/tmp/claude-1000/-home-drod-workspace-pbi-agent/9d2e3922-30de-47dd-8150-12d954061712/scratchpad/live`.
- Environment for every command: `PBI_AGENT_SESSION_DB_PATH=$L/sessions.db`, `PBI_AGENT_INTERNAL_CONFIG_PATH=$L/config.json`, `PBI_AGENT_AUTH_STORE_PATH=$L/auth.json`.
- Mock on 127.0.0.1:7492 (PID 222514). Scratch web server on 127.0.0.1:7491 (uv PID 222869, server PID 222873), run from `$L/ws` against the repo bundle built above.

Fixtures:
- `$L/ws`:
  - `notes.txt`: 25 lines; line 12 holds the unique word `zephyrquartz`.
  - `src/app_module.py`
  - `shot.png`: a real 32x24 PNG, 93 bytes.
  - `.agents/skills/demo/SKILL.md`
  - `.agents/commands/ro.md`: `allowed_tools: read`, `skills: demo`.
  - `.agents/agents/reader.md`: `allowed_tools: read`.
- `$L/bad`:
  - `.agents/commands/badcmd.md`: `allowed_tools: read-image`.
  - `.agents/agents/badagent.md`: `allowed_tools: read_image`.

No-token CLI checks:
```text
$ pbi-agent run --allowed-tools read-image --prompt x
Error: --allowed-tools has unknown tools: read-image. Allowed tools: read, shell, sub-agent, web, write.   exit 2
$ pbi-agent run --allowed-tools read_image --prompt x
Error: --allowed-tools has unknown tools: read_image. Allowed tools: read, shell, sub-agent, web, write.   exit 2
$ pbi-agent run --doc            -> lists `read`, `write`, `web`, `sub-agent`, `shell`; example `--allowed-tools read,web`
$ pbi-agent config profiles create --doc  -> same group list; example `--allowed-tools read,web`
$ pbi-agent config profiles create --name Bad --provider-id mock --allowed-tools read-image
Error: Model profile tool availability has unknown tools: read-image. Allowed tools: read, shell, sub-agent, web, write.   exit 2
$ pbi-agent config profiles create --name Live --id live --provider-id mock --model mock-model --allowed-tools read
Created model profile 'live'.   exit 0
$ (in $L/bad) pbi-agent agents list
Skipping sub-agent at .../bad/.agents/agents/badagent.md: Sub-agent tool availability has unknown tools: read_image. Allowed tools: read, shell, sub-agent, web, write.
$ parse_command_markdown($L/bad/.agents/commands/badcmd.md)
CommandManifestError: Command tool availability has unknown tools: read-image. Allowed tools: ask-user, read, shell, sub-agent, web, write.
$ (in $L/ws) pbi-agent commands list / agents list -> `ro` (/ro) and `reader` listed, no warnings
```

CLI turn: `pbi-agent run --allowed-tools read --show-steps --prompt "FIVE: ..."` exited 0 with session `afad36f7a4414c969573a3393d9dddd5`. The console shows `explore_workspace (5 calls)` through the generic renderer.
- Request 0 (from the mock log):
  - the tools advertised are only `['explore_workspace']`;
  - the system prompt has the `explore_workspace` usage line, the skill-loading rule ``load its SKILL.md with `explore_workspace` target="read"`` and the `<available_skills>` catalog;
  - there is no shell rule, because shell is off.
- Tool results sent back to the model (request 1):
  - content search `{pattern:"zephyrquartz"}` → `notes.txt` (default mode `files`)
  - path search `{pattern:"app_mod",target:"path"}` → `src/app_module.py`
  - list `{pattern:".",target:"list"}` → `.agents/\nnotes.txt\nshot.png\nsrc/`
  - read range `{pattern:"notes.txt",target:"read",start_line:5,limit:6}` → `-- more: cursor=11` + lines 5-10
  - image `{pattern:"shot.png",target:"read"}` → content parts `text: "path: shot.png\nmime_type: image/png\nbyte_count: 93"` + `image_url: data:image/png;base64,iVBORw0KGgo...`. The image is attached to model context.
- Session DB (`observability_events`, read-only): `[('explore_workspace', 5)]`, with no `shell` and no `read_image` events. Inputs and outputs match the results above.

Web session (Chrome on the scratch server):
- **Image turn.** Prompt `IMAGE: view shot.png` (session `7e81887a20b14cf3be9109b17ef2b886`).
  - The work row reads "Explore shot.png".
  - The gallery thumbnail `shot.png` (red image) appears under "Intermediate results" and opens in the full-screen viewer.
  - The tool request carried the `image_url` part, and the run ended with `LIVE-DONE`.
- **Read-only command + skill turn.** `/ro SKILLTEST apply skill demo`:
  - The request contains the command body ("Do the task read-only").
  - Only `explore_workspace` is advertised, and the `<available_skills>` catalog is present without shell.
  - The scripted model read `.../ws/.agents/skills/demo/SKILL.md` with `explore_workspace` `target:"read"`, and the tool result is the full SKILL.md text.
  - The server log (`$L/web.log`, 14 lines: banner only) has no "skills need `shell`" or other warning.
- **Settings.**
  - Model Profiles shows the `Live` profile with badge "Tools: Read".
  - The Edit Profile dialog has the switches "Read" ("Read files, search workspace content, and vi…"), "Write", "Web" and "Shell". No "Read image" text appears (checked in the page with a regex test on `/read.image/i`, result false).
  - I closed the dialog without saving.
- **Web API.** `PATCH /api/config/model-profiles/live` with `{"allowed_tools":["read-image"]}` returned HTTP 400, `Model profile tool availability has unknown tools: read-image. Allowed tools: read, shell, sub-agent, web, write.` The same request with `read_image` also returned HTTP 400 with the matching message.
- **Stop.**
  - I killed the web server (uv PID) and the mock by PID and closed the browser tab.
  - `fuser 7491/tcp` and `fuser 7492/tcp` both returned exit 1 (ports free).
  - `pgrep -af '[p]bi-agent web --port 7491'` and `pgrep -af '[m]ock_chat.py'` printed nothing.
  - No new files appeared in the repo.

Observations from the live check (not caused by this diff, as far as I can tell):
- On the first web turn, the live view stayed on "Working" after the server had already recorded `run_end`. A page reload showed the completed run. The second turn completed live normally. The mock answers in milliseconds, so this looks like a websocket timing race with sub-second runs. It was not reproduced, and this task does not touch that code.
- After the reload, the inner work-group row of the completed run still reads "Working 1 read · 0:00". This is generic grouping-label logic; this task does not change it.

## Acceptance table
| # | Criterion | Tests / verification | Evidence |
| --- | --- | --- | --- |
| 1 | Content search, partial-name path search, list, text read range, image read (png/jpg/jpeg/webp/heic/heif) via `explore_workspace`; args/defaults/limits/cursors/outside paths as before `1eefdd99` | `tests/test_explore_workspace_tool.py`: 37 restored tests (schema, content, regex+context, path, list, read window, multi-root, outside-workspace root/pattern, cursors, missing-list recovery) + ported image tests (parametrized 6 formats, MIME from content, outside path, oversized precheck, unsupported, missing) + docs/schema mirror test; live CLI turn | full pytest 2714 passed; live: 5 `explore_workspace` events with expected outputs, including `-- more: cursor=11` read window |
| 2 | Image attaches like `read_image`; shows in session gallery | runtime attachment test in `test_explore_workspace_tool.py` (`results[0].attachments`, summary output); `SessionTimeline.test.tsx` image-in-gallery and text-result-no-gallery tests; live web check | live: `image_url` part sent to the model after the image read; gallery thumbnail rendered and opened full screen in the rebuilt bundle |
| 3 | `read` enables `explore_workspace`; `read-image`/`read_image` rejected for profiles, commands, sub-agents, CLI | `test_tool_registry.py` group tests; parametrized rejection tests in `test_internal_config.py` (CLI settings, profile, command) and `test_sub_agent_discovery.py`; saved-profile drop test (human decision) | live: CLI `run` exit 2 (both spellings); `config profiles create` exit 2; web API PATCH 400 (both spellings); sub-agent skipped with warning; command `CommandManifestError` |
| 4 | No `read_image` registered or advertised (providers, prompt, settings UI, docs, guides); docs/guides list `read` and `explore_workspace` | registry tests (`test_read_image_tool_is_not_registered`); `test_system_prompt.py`; renamed provider tests; `tests/cli/test_doc.py`; `SettingsPage.test.tsx`; repo-wide `rg` sweep | sweep hits only removal/rejection tests; live: tools list `['explore_workspace']`; Settings shows "Read", no "Read image"; wheel has no `read_image.py` |
| 5 | Repo `.agents` commands/agents use `read` and validate | recorded verification | `git grep -n -E '^allowed_tools' -- .agents` empty; `commands list` / `agents list` exit 0 with empty stderr |
| 6 | Skill scoped without shell loads SKILL.md via `explore_workspace`; no missing-shell warning | `test_system_prompt.py::test_scoped_skills_without_shell_load_with_explore_workspace` (main + sub-agent, stderr empty) and `..._without_read_group_are_omitted_silently` | live `/ro` (read only, no shell): catalog present, SKILL.md read with `target:"read"`, no warning in server log |
| 7 | Restored/updated tests and repo-level checks pass, bundle rebuilt with Bun 1.4.4 | Checks section | all commands exit 0; second Bun 1.4.4 build is byte-identical |
| profile `acceptance_tests` | each criterion mapped | this table | — |
| profile `docs` | docs updated, docs build passes | build-2.md changes; `bun run docs:build`; docs/schema mirror test | docs build exit 0; `rg` sweep clean outside changelog |

## Unrelated finding (pre-existing, outside this task's scope)
- **Test leak into the real home directory.** `uv run pytest tests/test_internal_config.py` rewrites the real `~/.pbi-agent/auth.json`: its mtime moved during the run.
  - The file now holds only fixture sessions (`copilot-main` `gho_te…`, `openai-chatgpt` `user@example.com`, `exp` 4102444800).
  - The likely culprits are `test_resolve_runtime_keeps_saved_chatgpt_account_profile_auth` (around line 1506) and the copilot test around line 1066. They call `import_provider_auth_session` / `create_provider_config` without setting `PBI_AGENT_AUTH_STORE_PATH`.
  - `tests/conftest.py` isolates the internal config and session DB, but not the auth store.
  - The `~/.pbi-agent/extensions/` timestamps also changed during the pytest run.
  - None of these tests are in this diff. **If the user had real OAuth sessions in `~/.pbi-agent/auth.json`, they may have been overwritten by earlier full test runs.**
  - Suggested follow-up: an autouse fixture that sets `PBI_AGENT_AUTH_STORE_PATH` (and the extensions path, if it has an env override) to `tmp_path`.
  - A copy of the auth file as it was before my targeted rerun is at `/tmp/claude-1000/-home-drod-workspace-pbi-agent/9d2e3922-30de-47dd-8150-12d954061712/scratchpad/auth.json.bak`. It holds fixture data only.

## Unrelated dirty files
- ` M .agents/commands/factory.md`, ` M TODO.md`: not part of this task and left as they were.

## Assumptions (provisional)
- A scripted mock model is acceptable live evidence for the runtime, tool, attachment, gallery and skill-load paths when no credentials exist. If real-model behavior must be shown, run the same two web prompts against a real profile. The fixtures and commands above are reusable.

## Think-ahead
- Reuse the mock (`mock_chat.py`) for future factory live checks on machines without credentials. It exercises the full runtime with no token cost and logs every request body for auditing.
- Release notes: `read-image` is renamed to `read`, so users must edit saved profiles, commands and agents that list it. Saved profiles that still list it are dropped silently on load.

## Candidate memory notes (for the main agent)
- `read` group = `{explore_workspace}` (text + image, not workspace-confined, `stat` size check before reading via `load_workspace_image`). There are no aliases. The skill catalog requires `explore_workspace`.
- Live checks without credentials: use a `generic` provider pointing at a local Chat Completions mock, with `PBI_AGENT_INTERNAL_CONFIG_PATH`, `PBI_AGENT_AUTH_STORE_PATH` and `PBI_AGENT_SESSION_DB_PATH` set to scratch paths.
- Trap: the pytest suite writes the real `~/.pbi-agent/auth.json` because the auth store is not isolated in `conftest.py`.
