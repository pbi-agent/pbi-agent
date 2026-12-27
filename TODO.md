# Release v0.82.0

- [x] Inspect release set. 11 local commits since v0.81.0, `origin/master` has no others, no open PRs.
- [x] Bump version, lock and changelog; verify version and links match commits.
- [x] Run all release validation. 4,000 Python tests (20 skipped), 1,688 web tests, static checks, builds, docs and quality gates passed; live UI check passed.
- [x] Commit release-scoped paths, push and open PR. c11faaf5, #552; 11 local commits plus release commit.
- [x] Merge after PR checks pass. All six passed; merged as a8e54791.
- [x] Verify Release run, tag, release body and PyPI upload. Run 52065804624 passed.
- [x] Record release in `MEMORY.md`.

# Evaluate LFM3-1.7B instruct (Q4_K_M) for local helper tasks

- [x] Download pinned GGUF to scratch; SHA-256 matches Hugging Face.
- [x] Build cases from this repo and its sessions: 15 titles, 14 commits, 15 drafts, 20 next prompts.
- [x] Run production, short, thinking and few-shot prompts on `llama-server` b12320; first few-shot run discarded (missing start token), rerun valid.
- [x] Judge outputs. Instruct is enough only for light draft cleanup; not for commits or next prompt, and worse than oot-oneliner on titles.
- [x] Repeat with the QAD Q4_0 build (SHA-256 verified), same cases and prompts; commits with thinking skipped. Cleaner drafts and titles, commits and next prompt still fail.
- [x] Query Artificial Analysis (free tier): no scores, size or licence for small models, so it cannot rank them.
- [x] Benchmark cached Nanbeige4.3-3B Q4_K_M, thinking off, same cases: commits 8/14, titles 13/15, drafts 14/15, next prompt 4/20 exact.
- [-] Compare smaller Apache-2.0 candidates (MiniCPM5-2B, Qwen3.5-2B, Granite 4.2 3B). Dropped at user request.

# Next prompt suggestion after each turn

- [x] Agree on scope with user.
- [x] Trace turn end, provider history, events, settings and composer; write plan.
- [x] Get advisor (Fable 5.2) agreement on the plan. Agreed in round 2 after four changes.
- [x] Backend: generate suggestion from session's own request shape, cached prefix reused; provider tests prove identical prefix.
- [x] Backend: setting, on by default, saved through config API; tests.
- [x] Web session: publish and clear suggestion, never block or alter the session; tests.
- [x] Frontend: suggestion UI, sent only on click; Settings switch; tests.
- [x] Run all checks, bundle build and live browser check. 4,030 Python (20 skipped), 1,697 web tests; live on Claude, ChatGPT, Gemini. Browser check found and fixed a dropped live event. One web test failed once under parallel load, passed on both reruns.
- [x] Independent review, fix findings, rerun checks. Two P2 and one P3 fixed; second review passed. 4,032 Python tests passed (20 skipped).
- [x] Compare with a dedicated request on 73 past turns: same accuracy (27% vs 29%), 4 to 8 times cheaper with a small model. User chose to replace.
- [x] Get advisor agreement on the replacement plan.
- [x] Replace session-shaped request with dedicated text request (all user and assistant messages, no tools); remove old mechanism; tests.
- [x] Add model selection to config API and Settings; tests and docs.
- [x] Run all checks, live check and independent review. 4,026 Python (20 skipped), 1,698 web tests; live with ChatGPT; review passed after two fixes. Copilot not tried live.
- [ ] Ship after user approval.
- [x] Record change in `MEMORY.md`.
