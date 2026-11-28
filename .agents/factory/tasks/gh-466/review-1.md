No findings.

# Review gh-466, reviewer round 1

Scope: the uncommitted working tree for gh-466 (61 tracked files plus the untracked `src/pbi_agent/tools/explore_workspace.py`, `tests/test_explore_workspace_tool.py` and 7 new bundle assets). `.agents/commands/factory.md`, `TODO.md` and `.agents/factory/**` are out of scope.

### Findings

No findings.

### Overall Correctness

- `overall_correctness: patch is correct`
- `overall_explanation: The restored tool matches the 1eefdd99^ blob except for the three planned adaptations. read_image, its aliases and its UI/console surfaces are fully removed. read-image/read_image fail validation on every entry point, and skills load through explore_workspace without the shell warning. Targeted tests pass, and real-model runs with the worker-nano profile exercised all five operations, the image attachment and the skill load.`
- `overall_confidence_score: 0.9`

## Verification notes

Tool against history (`git show 1eefdd99^:src/pbi_agent/tools/explore_workspace.py` vs the working tree): the only differences are (a) `load_image_bytes` replaced by `load_workspace_image`, (b) a private `_normalize_positive_int` with the body copied verbatim from the old `workspace_access.normalize_positive_int`, and (c) `_handle_image_file` calling `load_workspace_image(root, str(target_path))`. `SPEC`, schema, `DEFAULT_LIMIT=50`, `MAX_LIMIT=1000`, `MAX_CONTEXT_LINES=20`, the cursor and start_line normalizers, the image-extension set and the error handling are all unchanged. The current `resolve_safe_path` and `relative_workspace_path` are identical to the pre-`1eefdd99` ones, so outside-workspace behavior is preserved. `load_workspace_image` re-resolves the already absolute path (a no-op) and runs the `stat()` size check before `read_bytes`. Its label is the same `relative_workspace_path`, and errors surface through the handler's generic `except Exception` as `ToolOutput(is_error=True)`.

Removal sweep (excluding changelog, `.agents`, `MEMORY.md` and tests):

```text
$ rg -n -i "read[_-]image" . --glob '!docs/changelog/**' --glob '!.agents/**' --glob '!MEMORY.md' --glob '!node_modules/**' --glob '!.git/**' | grep -v '^./tests/'
(no output)
$ grep -l -E "bEJDqA7M|DYMffkxf|CKOdXPR5|BmlT1Qp9|CVpYT0Vr|DZy8K6tR|DzLjULXY" -r src/pbi_agent/web/static/app
(no output; no stale chunk references)
```

Other checks:
- The removed `tool_runtime._uses_raw_text_output` is not needed, because `render_generic` passes strings through. The runtime tests assert `output == "notes.txt"`.
- `raw_output.py`'s "Read it with shell" notice is shell-only.
- `uv.lock` adds only the `codetool-explore` block and the `pbi-agent` dependency entries.

Targeted tests (HOME redirected to scratch):

```text
$ HOME=<scratch>/home uv run pytest tests/test_explore_workspace_tool.py tests/test_tool_registry.py tests/test_internal_config.py tests/test_system_prompt.py tests/test_sub_agent_discovery.py tests/test_display_formatting.py tests/cli/test_doc.py
723 passed in 6.66s
```

Real-model check (user-provided `worker-nano` profile, claude-haiku-5.5, run in the scratch fixture workspace `<scratch>/live/ws` with scratch session DB `<scratch>/live/real-sessions.db`):

```text
$ pbi-agent --profile-id worker-nano run --allowed-tools read --show-steps --prompt "...zephyrquartz... app_mod... list... lines 5-10 of notes.txt... shot.png dominant color"
explore_workspace (5 calls): list ".", read notes.txt start_line 5 limit 6, path "app_mod", read shot.png, content "zephyrquartz"
answer: notes.txt; src/app_module.py; .agents/, notes.txt, shot.png, src/; lines 5-10; "shot.png is a solid red image."   exit 0
$ pbi-agent --profile-id worker-nano run --allowed-tools read --show-steps --prompt 'Use $demo skill and follow it.'
explore_workspace (1 call, SKILL.md path) -> "DEMO-SKILL-LOADED"   exit 0, no warning in output
session DB tool events: [('explore_workspace', 6)]
```

Acceptance criteria:
1. Met. Restored and ported tests cover all five operations. The real-model run used every operation.
2. Met. Runtime attachment test, gallery tests, and the real model saw the image.
3. Met. Parametrized rejection tests cover CLI, profile, command and sub-agent, plus the saved-profile drop test.
4. Met. Registry test and the sweep above.
5. Met. No `allowed_tools` lines in `.agents`.
6. Met. Prompt tests, and the real skill load without shell showed no warning.
7. Met. Builder's full-suite results, plus the targeted rerun above.

The `acceptance_tests` profile check (every criterion mapped) and the `docs` profile check (docs, guides and the docs/schema mirror test updated; build.md reports `docs:build` green) are both met.

No findings.
