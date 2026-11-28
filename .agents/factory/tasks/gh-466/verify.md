# Verify: gh-466

verify: pass

Run by the conductor on the working tree after both agent reviewers were clean (no `fix-N`, so no source change since the live check in `build.md`).

## Full validation
| Check | Result |
| --- | --- |
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 607 files already formatted |
| `uv run basedpyright` | 0 errors, 0 warnings, 0 notes |
| `HOME=<scratch> uv run pytest` | 2714 passed, 9 skipped |
| `bun run test:web` | 61 files, 899 tests passed |
| `bun run lint` | pass |
| `bun run typecheck` | pass |
| `bun run docs:build` | build complete |
| `bunx bun@1.4.4 run web:build` | `git status --short` identical before and after (no bundle drift) |

pytest ran with a scratch `HOME` because the suite writes test tokens to the real `~/.pbi-agent/auth.json` (pre-existing isolation leak, out of scope, see `task.md` environment notes).

## Live smoke check (real provider)
Fixture workspace from `build.md` (`<scratch>/live/ws`), scratch session DB (`PBI_AGENT_SESSION_DB_PATH=<scratch>/live/verify-sessions.db`), saved profile `worker-nano` (GitHub Copilot, claude-haiku-5.5):

```text
pbi-agent --profile-id worker-nano run --allowed-tools read --show-steps -p "<find zephyrquartz, find app_mod, list ., read notes.txt lines 5-10, dominant color of shot.png>"
explore_workspace {"limit": 6, "pattern": "notes.txt", "start_line": 5, "target": "read"}
explore_workspace {"pattern": "app_mod", "regex": false, "target": "path"}
explore_workspace {"pattern": ".", "root": ".", "target": "list"}
explore_workspace {"pattern": "shot.png", "target": "read"}
explore_workspace {"pattern": "zephyrquartz", "regex": false}
exit 0; answer: notes.txt, src/app_module.py, directory listing, six "plain text." lines, shot.png dominant color red
```

Five `explore_workspace` calls, no errors, no other tool; the model named the image color, so the image reached its context.

```text
pbi-agent run --allowed-tools read-image -p x
Error: --allowed-tools has unknown tools: read-image. Allowed tools: read, shell, sub-agent, web, write.   (exit 2)
```

## Acceptance criteria
| # | Verdict | Evidence |
| --- | --- | --- |
| 1 | confirmed | Live turn above (content, path, list, read range, image); `tests/test_explore_workspace_tool.py` in the full suite; reviewer diffed the tool against `1eefdd99^` (only the 3 planned adaptations) |
| 2 | confirmed | Live turn: model described the image. Gallery: `SessionTimeline.test.tsx` gallery tests in `test:web`; web live check in `build.md` (thumbnail + full screen, scratch server, mock model). Web gallery not re-driven here: no source change since build |
| 3 | confirmed | Live CLI rejection above; registry, config, command and sub-agent rejection tests in the full suite |
| 4 | confirmed | `rg` sweeps in `build.md` and `review-1.md` (hits only in tests asserting absence, changelog, `.agents`, `MEMORY.md`); `tests/cli/test_doc.py`, `test_system_prompt.py`, `SettingsPage.test.tsx` pass |
| 5 | confirmed | `git grep -n -E '^allowed_tools' -- .agents` empty; `pbi-agent commands list` succeeds |
| 6 | confirmed | `test_system_prompt.py` skill cases pass; real-provider skill load without shell recorded in `review-1.md`; mock `/ro` web run in `build.md` with no warning |
| 7 | confirmed | Full validation table above, bundle rebuilt under Bun 1.4.4 with no drift |

## Limits
- The web gallery was shown live only with a scripted mock model (build stage); the real-provider live checks were CLI turns.
