# TODO

- [x] Discover `config user-profile` via CLI help only — every attribute and its flag identified without reading code
- [x] Update each attribute in a scratch HOME — each change confirmed by `show`
- [x] Probe invalid input, clearing and reset — exit codes and messages recorded
- [x] Report findings — clarity verdict per attribute
- [x] Read config CLI, guides and tests — all `config profiles` references and error paths located
- [x] Rename `config profiles` to `config model-profiles` with alias — both names run, help lists only the new one
- [x] Fix evaluation items 1–6 — each reproduced case gives the improved output
- [x] Update guides and tests — CLI and doc tests cover new behavior and pass
- [x] Run checks — ruff, basedpyright, pytest, quality gate results recorded
- [x] Retest through CLI in scratch HOME — original evaluation cases confirmed
- [x] Remove the `config profiles` alias (user decision) — old name exits 2 and points to `model-profiles`; checks pass again

- [x] Review profile rename and user-profile changes for regressions
- [x] Probe CLI in scratch HOME — CLI suite passed (2 skipped); reproduced non-UTF-8 stdin and JSON issues.
- [x] Locate profile encoding assumptions and confirm command syntax
- [x] Fix stdin and JSON encoding with regression coverage
- [x] Document config user-profile in CLI reference
- [x] Verify CLI suite, Python checks, docs build and changed-file gate — passed (753 CLI tests, 2 skipped)

- [x] Route live `text` blocks to the plain renderer.
- [x] Verify streaming updates and switching languages in a regression test.
- [x] Verify frontend suite, lint, types, bundle and changed-file quality.
- [x] Identify browser entry point for simulated assistant previews.
- [x] Verify incremental text and highlighted code in Chrome and clean up.
