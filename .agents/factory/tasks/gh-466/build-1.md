build: checks-pass

# Build group 1 — Python: dependency, tool, groups, prompt, console (gh-466)

Scope: plan.md "Group 1" only. Groups 2-4 (CLI guides / docs / README / AGENTS.md, webapp + bundle, full validation + live check) not touched.

## Starting state
`git status --short` before edits: ` M .agents/commands/factory.md`, ` M TODO.md`, `?? .agents/factory/tasks/gh-466/`. All three are unrelated to this group and were left as they were.

## Changed files
Dependency
- `pyproject.toml`: added `"codetool-explore==0.7.1",` right after `codetool-shell`.
- `uv.lock`: `uv lock` + `uv sync`. Diff is +16 lines only: the `codetool-explore` 0.7.1 package block (sdist + 6 wheels: macOS x86_64/arm64, manylinux x86_64/aarch64, win amd64/arm64) and the two `pbi-agent` dependency entries. Nothing else changed.

Tool
- `src/pbi_agent/tools/explore_workspace.py` (new): taken with `git show 1eefdd99^:src/pbi_agent/tools/explore_workspace.py`. The full diff against the history blob is:
  - imports `detect_image_mime_type, load_workspace_image` from `pbi_agent.media` instead of `load_image_bytes`;
  - imports only `relative_workspace_path`, `resolve_safe_path` from `workspace_access`, and adds a private `_normalize_positive_int` with the same body (default `upper_bound=MAX_LIMIT`); the three call sites use it;
  - `_handle_image_file` calls `load_workspace_image(root, str(target_path))` (decision 1: `stat()` size check before reading, same label and summary dict).
  SPEC description, prompt_usage and parameters_schema are the same as in history (decision 4).
- `src/pbi_agent/tools/read_image.py`: deleted.
- `src/pbi_agent/tools/registry.py`: imports and registers `explore_workspace` in place of `read_image` (same slot, after `write_file`).

Groups and validation
- `src/pbi_agent/tools/availability.py`: `"read": frozenset({"explore_workspace"})`. Deleted `BUILTIN_TOOL_CATEGORY_ALIASES` and `normalize_tool_categories`. `enabled_builtin_tool_names` loops over `allowed_tools` directly.
- `src/pbi_agent/config.py`: dropped the import and both `self.allowed_tools = normalize_tool_categories(...)` lines (`Settings.validate`, `ModelProfileConfig.validate`). `_normalize_command_allowed_tools` is back to the form it had before `1eefdd99`, and the `ask_user` alias is kept. Loader (`_profile_from_payload`) unchanged (human decision).
- `src/pbi_agent/agent/sub_agent_discovery.py`: back to `allowed_tools = parse_csv_setting(metadata.get("allowed_tools"))`.

System prompt (`src/pbi_agent/agent/system_prompt.py`)
- Re-added `_READ_TOOL_NAMES = frozenset({"explore_workspace"})`.
- The rule line appears only when `shell` is active:
  - with `explore_workspace` also active: ``Read/search files with `explore_workspace`, not `shell` ``;
  - otherwise: ``Use `shell` to read/search files``.
  - Either form gets `; prefer file edit tools for changes` when a write tool is active, then `.`.
- Skill rule: ``- Before applying matched skill, load its SKILL.md with `explore_workspace` target="read" from listed location.``
- In `get_system_prompt` and `get_sub_agent_system_prompt`, the skill catalog is gated on `"explore_workspace" in active_names`. Both `else:` branches and `_warn_skills_need_shell` are deleted.

Console (`src/pbi_agent/display/formatting.py`)
- Removed the `read_image` / `read-image` entries from `TOOL_STYLE_MAP`, `TOOL_ICONS` and `TOOL_BORDER_STYLES`. Removed `format_read_image_item`, its `route_function_result` branch and its `__all__` entry. `console_display.py` had no `read_image` branch, so it is not edited.

Tests
- `tests/test_explore_workspace_tool.py` (new): taken from `1eefdd99^` (37 tests) and adapted:
  - `output_json` became `output` in the three runtime tests;
  - the error test asserts `output == "error: invalid regex: unterminated character set at position 0"` and the `payload` envelope;
  - the tracer-metadata assertion needed no change.
  - Image cases ported from `test_read_image.py`:
    - MIME detected from content, not extension;
    - parametrized png/jpg/jpeg/webp/heic/heif (summary + attachment);
    - absolute path outside the workspace;
    - oversized file rejected before `Path.read_bytes` runs (monkeypatched to raise);
    - unsupported content (`fake.png` holding text);
    - missing image.
  - New runtime test: an image read through `execute_tool_calls` gives one attachment and `output == "path: shot.png\nmime_type: image/png\nbyte_count: 24"`.
  - The file has 44 test functions; the parametrized cases bring the count to 106.
- `tests/test_read_image.py`: deleted. Its group tests moved to:
  - `tests/test_tool_registry.py`:
    - `read` maps to `{explore_workspace}`; `read-image` / `read_image` are not groups;
    - `allowed_tools=("read",)` enables `explore_workspace`, and `("shell",)` excludes it;
    - no `read_image` spec or handler is registered.
    - The expected built-in set now lists `explore_workspace`.
  - `tests/test_internal_config.py`: parametrized `read-image` / `read_image` rejection for `Settings.validate()` (`--allowed-tools`), `ModelProfileConfig.validate()` and command frontmatter (`CommandManifestError`). New `test_saved_profile_with_removed_read_image_group_is_dropped_on_load` (human decision: the profile is dropped, nothing raises).
  - `tests/test_sub_agent_discovery.py`: parametrized `test_skips_removed_read_image_group`. The agent is skipped, and the stderr warning names the unknown group.
- `tests/test_system_prompt.py`:
  - The skill-loading assertion now expects the new rule text.
  - `test_scoped_skills_without_shell_warn_and_are_omitted` is replaced by:
    - `test_scoped_skills_without_shell_load_with_explore_workspace` (main and sub-agent): catalog and new rule line present, stderr empty;
    - `test_scoped_skills_without_read_group_are_omitted_silently` (main and sub-agent): `allowed_tools=("shell",)` gives no catalog and empty stderr.
  - Added `test_tool_usage_rule_line_follows_read_and_write_groups`, covering three variants: read+shell+write, read+shell, and shell+write.
  - Added `test_read_only_prompt_has_no_shell_rule_line`.
- `tests/test_display_formatting.py`: the two `read_image` tests are replaced by `test_explore_workspace_routes_to_generic_cli_display`. It asserts the generic formatter output and the `tool-call-generic` / `tool-group-generic` classes.
- `tests/test_console_display.py`: deleted `test_read_image_summary_shows_path_on_failure`.
- Mechanical renames (`read-image` → `read`, `read_image` → `explore_workspace`) in 15 files:
  - `test_openai_provider`, `test_generic_provider`, `test_github_copilot_provider`, `test_google_provider`, `test_anthropic_provider`, `test_xai_provider`, `test_provider_factory`;
  - `test_session`, `test_web_serve`, `test_frontmatter`, `test_project_skills`, `test_skill_discovery`, `test_sub_agent_discovery`, `test_internal_config`, `test_system_prompt`.
  - The call arguments were already explore-shaped (`{"pattern", "target"}`; `1eefdd99` had changed only the tool name), so no argument rewrite was needed.
- No test that depended on alias normalization or de-duplication was left. Those tests lived only in `test_read_image.py`, which is deleted.

## Deviations from the plan
- The command-frontmatter rejection test asserts `Allowed tools: ask-user, read, shell,` instead of `Allowed tools: read,`. Reason: the command path adds the command-only `ask-user` group, which sorts first (actual message: `Command tool availability has unknown tools: read-image. Allowed tools: ask-user, read, shell, sub-agent, web, write.`). The CLI and profile messages start with `Allowed tools: read,` as planned.
- The private helper is named `_normalize_positive_int` (with the underscore) to match "private helper" in decision 2. No test imports it.
- The docs mirror-guard test (parse the `## explore_workspace` parameter table in `docs/tools.md` and compare it with `SPEC.parameters_schema` keys) is **not added in this group**. It depends on the group 2 docs section, which does not exist yet; adding it now would fail `uv run pytest` under `-x`. Pending for group 2 (see below).
- The plan's sweep command `rg ... src/pbi_agent --glob '!web/static/**' --glob '!cli/guides/**'` does not exclude those folders when the search root is `src/pbi_agent` (rg prints the guide lines). I filtered by path with `grep -v` instead; the result is below.

## Checks
```text
$ uv run ruff check .
All checks passed!            (exit 0)

$ uv run ruff format --check .
601 files already formatted   (exit 0)

$ uv run basedpyright
0 errors, 0 warnings, 0 notes (exit 0)

$ uv run pytest tests/test_explore_workspace_tool.py tests/test_tool_registry.py tests/test_internal_config.py tests/test_system_prompt.py tests/test_sub_agent_discovery.py
299 passed in 1.32s           (exit 0)

$ uv run pytest
2713 passed, 9 skipped in 66.03s   (exit 0; known flaky test did not fail)

$ rg -n -i "read[_-]image|normalize_tool_categories" src/pbi_agent | grep -v '^src/pbi_agent/web/static/\|^src/pbi_agent/cli/guides/'
(no output)
# remaining files with hits, all owned by later groups:
src/pbi_agent/web/static/app/assets/SettingsPage-CVpYT0Vr.js   (group 3 bundle)
src/pbi_agent/web/static/app/assets/SessionPage-BmlT1Qp9.js    (group 3 bundle)
src/pbi_agent/cli/guides/run.md                                (group 2)
src/pbi_agent/cli/guides/config.profiles.update.md             (group 2)
src/pbi_agent/cli/guides/config.profiles.md                    (group 2)
src/pbi_agent/cli/guides/config.profiles.create.md             (group 2)
```

Recorded verifications (acceptance map)
```text
# criterion 3, CLI value
$ uv run python3 -c "Settings(api_key='k', provider='openai', allowed_tools=('read-image',)).validate()"
--allowed-tools has unknown tools: read-image. Allowed tools: read, shell, sub-agent, web, write.

# criterion 4, registry
registered: ['apply_patch', 'ask_user', 'background_task', 'explore_workspace', 'read_web_url', 'replace_in_file', 'shell', 'sub_agent', 'web_search', 'write_file']

# criterion 5
$ git grep -n -E '^allowed_tools' -- .agents
(no output, exit 1)
$ uv run pbi-agent commands list   -> exit 0, stderr 0 bytes
$ uv run pbi-agent agents list     -> exit 0, stderr 0 bytes
```

Acceptance coverage from this group:
- Criterion 1: the restored and ported tests in `tests/test_explore_workspace_tool.py`.
- Criterion 2, backend half: the image tests plus the runtime attachment test.
- Criterion 3: the registry group tests and the parametrized rejection tests for CLI, profile, command and sub-agent, plus the saved-profile drop test.
- Criterion 4: the registry test, the prompt tests and the renamed provider tests. The guides, docs and settings UI parts are still pending.
- Criterion 5: the recorded verification above.
- Criterion 6: the new `test_system_prompt.py` cases for the main prompt and the sub-agent prompt.

## Pending for later groups
- Group 2:
  - The CLI guides still document `read-image` (4 files listed above). `tests/cli/test_doc.py` passes today because it does not check group literals; the `rg` sweep is the guard.
  - Docs, `README.md`, and `AGENTS.md:75` (`read_image` in "Core tools").
  - The docs mirror-guard test in `tests/test_explore_workspace_tool.py`, to add once the `## explore_workspace` parameter table exists in `docs/tools.md`.
- Group 3: the webapp gallery, labels and settings group id, plus a bundle rebuild with Bun 1.4.4. The static bundle still contains `read_image` / `read-image`.
- Group 4: full validation, `uv build`, and the live CLI/web check.

## Assumptions (provisional)
- The "missing image" error case asserts only `is_error` and that there are no attachments. The message comes from the `codetool-explore` read path, because `_is_supported_image_path` is false for a file that does not exist, so it is not pinned. Pinning it would test library wording rather than our behavior.
- Old sessions and timelines with `read_image` entries are not handled (decision 7). Nothing in Python needed a compatibility branch.

## Think-ahead
- For the group 4 live check, the fastest no-token proof of criterion 3 is `uv run pbi-agent run --allowed-tools read-image --prompt x`. It should print the `--allowed-tools has unknown tools: read-image. Allowed tools: read, shell, sub-agent, web, write.` line shown above.

## Candidate memory notes (for the main agent)
- `read` group = `{explore_workspace}` again. There are no aliases: `read-image` / `read_image` fail `_validate_allowed_tools`. The command error lists `ask-user` first.
- Image reads go through `load_workspace_image`, which checks size with `stat()` before reading.
- The skill catalog is gated on `explore_workspace` being active, and skills are omitted silently when `read` is disabled.
