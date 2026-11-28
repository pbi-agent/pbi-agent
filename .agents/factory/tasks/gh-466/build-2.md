build: checks-pass

# Build group 2: CLI guides, docs, repo instruction files (gh-466)

Scope: plan.md "Group 2" only, plus the docs mirror-guard test that group 1 deferred. Group 3 (webapp, static bundle) and group 4 were not touched.

## Starting state
`git status --short` before edits showed the group 1 changes, plus three files that are not part of this group: ` M .agents/commands/factory.md`, ` M TODO.md` and `?? .agents/factory/tasks/gh-466/`. They were left as they were.

## Changed files
CLI guides (`src/pbi_agent/cli/guides/`)
- `run.md`, `config.profiles.create.md`: `` `read-image` (alias `read`) `` is now `` `read` ``.
- `config.profiles.update.md`: `` `read-image`/`read` `` is now `` `read` ``. The examples now use `read,web` and `read,write,web,sub-agent,shell`.
- `config.profiles.md`: the example now uses `--allowed-tools read,web`.
- `parser.py` was not edited; its help text already says `read`.

Docs
- `docs/tools.md`:
  - Intro: text search, list and read go through `explore_workspace`, which also attaches images. `shell` is the fallback when `read` is off and `shell` is on (decision 5).
  - The group table maps `read` to `explore_workspace`.
  - `--allowed-tools` examples: `read`, `read,web,shell`, `read,web`. The frontmatter example uses `read,shell`.
  - The tool table row is now `explore_workspace`.
  - `## read_image` is replaced by `## explore_workspace`, which has:
    - a parameter table with the 12 schema keys;
    - a note that `root` and `pattern` can point outside the workspace;
    - examples for content search, text read, list and image view (`json` fences);
    - the tip, the output-format list and the skill-loading sentence;
    - an image paragraph: PNG/JPEG/WEBP/HEIC/HEIF, 20 MB limit, chosen by extension or by content, MIME type always detected from content, transcript gets `path`/`mime_type`/`byte_count`.
  - The intro paragraph says successful text results reach the model as plain text, without JSON wrapping.
- `docs/cli.md`:
  - `read-image` is now `read` in the command and agent frontmatter examples, the group lists (161, 210, 377) and the run option row (454).
  - The image table header (468) is now `` `explore_workspace` image read ``.
- `docs/model-profiles.md`: examples, the Tool visibility row and the group table now use `read` → `explore_workspace`.
- `docs/customization/commands.md`: examples and the group table use `read`. The skills sentence now says skills need the `read` group because the model loads `SKILL.md` with `explore_workspace`.
- `docs/customization/sub-agents.md`: examples and the group table use `read`. Skill loading needs the `read` group (`SKILL.md` through `explore_workspace`).
- `docs/customization/instructions.md`: the built-in tools list names `explore_workspace`.
- `docs/customization/skills.md`: skills load with `explore_workspace` `target: "read"`, then `explore_workspace` or bounded shell. The catalog is advertised only when `read` is enabled and is omitted silently otherwise. There is no warning text (decision 10).
- `docs/session-commands.md`:
  - The tool example is `explore_workspace`.
  - The fastapi command example is `allowed_tools: read,web,shell`.
  - The group list uses `read`; the examples are `read,shell` and `read,ask-user`.
- `docs/providers.md:137`: image inspection now happens "through `explore_workspace` image reads".
- `docs/web-ui-working-items-grouping-plan.md`: only the three `read_image` mentions were dropped (decision 9). The `explore_workspace` rows are kept.
- `docs/changelog/v0.51.0.md`: left as is (history).

Repo instruction files
- `README.md:30`: "Shell output is returned raw with size guardrails and stream compression, while workspace search, read, list, and image view operations go through `explore_workspace`, which uses `codetool-explore` to return compact, model-ready file evidence."
- `AGENTS.md:75`: "Core tools include `apply_patch`, `shell`, `sub_agent`, `explore_workspace`, and `read_web_url`." No other line changed.

Test (deferred from group 1)
- `tests/test_explore_workspace_tool.py`: added `_documented_explore_workspace_parameters()` and `test_docs_tools_parameter_table_matches_explore_workspace_schema`.
  - The helper parses the `## explore_workspace` parameter table in `docs/tools.md`.
  - The test asserts there are no duplicate rows and that the set of names equals `SPEC.parameters_schema["properties"]`, so a missing or extra row in either place fails it.
  - Sanity check: the parser returns the 12 names in schema order.

## Deviations from the plan
- `docs/tools.md` image sentence: the plan's wording was "detected from content". I wrote "a file is read as an image when its extension is ... or when its content is one of those formats; the MIME type is always detected from file content". Reason: `_is_supported_image_path` also accepts files without an image extension when their leading bytes match, so the plan's short form would be incomplete.
- `docs/customization/skills.md`: added one sentence saying the catalog is omitted when `read` is disabled. This documents restored behavior (decision 10); no warning is described.
- `docs/session-commands.md` line 156 (the plan said 156): the old text was `read,web,shell` and the current text was `web,shell`, so I restored it to `read,web,shell` as the reverse hunk of `1eefdd99`.
- JS dependencies were not installed in the worktree, so `bun run docs:build` first failed with `vitepress: command not found` (exit 127). I ran `bun install --frozen-lockfile`, which changes no tracked files (git status unchanged), then reran the build.

## Contradictions sweep
I searched for stale claims that text is read through shell and that skills load with shell or `cat <location>`, in docs, README and the guides (changelog excluded):
`rg -n -i "(read|search)[a-z]* (and search )?(text |files )?(through|with|via) .?shell|shell.{0,40}(SKILL\.md)|SKILL\.md.{0,60}shell|missing.shell|need.{0,10}shell" docs README.md src/pbi_agent/cli/guides --glob '!docs/changelog/**'`
The only hit is the intended fallback sentence in `docs/tools.md:8`. Contradictions left: none.

## Checks
```text
$ uv run pytest tests/cli/test_doc.py tests/test_explore_workspace_tool.py
528 passed in 6.17s              (exit 0)

$ uv run ruff check .
All checks passed!               (exit 0)

$ uv run ruff format --check .
602 files already formatted      (exit 0)

$ bun run docs:build             (first attempt)
/usr/bin/bash: line 1: vitepress: command not found
error: script "docs:build" exited with code 127

$ bun install --frozen-lockfile
944 packages installed [23.49s]

$ bun run docs:build
✓ building client + server bundles...
✓ rendering pages...
build complete in 4.93s.         (exit 0)

$ rg -n -i "read[_-]image" docs README.md AGENTS.md src/pbi_agent/cli/guides --glob '!docs/changelog/**'
(no output, exit 1)
```
The full `uv run pytest` and `basedpyright` were not rerun. This group changed only Markdown and added one test; group 4 owns full validation.

## Acceptance coverage from this group
- Criterion 4: the docs and CLI guides no longer advertise `read_image` or `read-image` (rg sweep) and list the `read` group and `explore_workspace`. `tests/cli/test_doc.py` passes.
- Profile `docs`: user-visible docs are updated and `bun run docs:build` passes.
- Mirror guard: the `docs/tools.md` parameter table and `SPEC.parameters_schema` are now covered by a test in both directions. The group tables in the docs are checked only by the rg sweep, as the plan says.

## Pending for later groups
- Group 3:
  - webapp gallery (`SessionTimeline.tsx` `inspectedImages`, `KNOWN_TOOL_NAMES`, label, category);
  - removal of `ToolResult.tsx` `ReadImageToolResult`;
  - settings group id `read-image` → `read` in `ModelProfileModal.tsx` and `ModelProfilesSettingsSection.tsx`;
  - webapp tests;
  - bundle rebuild with Bun 1.4.4. Local Bun is 1.4.5; `node_modules` is now installed with 1.4.5, which does not matter for the lockfile.
  - The static bundle still contains `read_image` / `read-image`.
- Group 4: full validation (`uv run pytest`, `basedpyright`, `bun run lint`, `bun run typecheck`, `uv build`) and the live check.
- Conductor (not build items): the memory notes listed in plan.md. Release note: `read-image` is renamed to `read`, so users must edit saved profiles, commands and agents that list it.

## Assumptions (provisional)
- Docs example and table wording follows the pre-`1eefdd99` text. Today's facts are added where they differ: outside paths, HEIC/HEIF, the 20 MB limit, content-based detection.
- `docs/.vitepress/dist/` and `node_modules/` produced by the build and install are git-ignored, so they add nothing to the diff.

## Think-ahead
- For the group 4 live check, try a sub-agent or command frontmatter with `allowed_tools: read` and a `skills:` entry. The `docs/customization/*` sentences now promise that this loads `SKILL.md` without shell, which is a quick end-to-end check of criterion 6 against the docs.
