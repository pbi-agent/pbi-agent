# Release v0.82.0

- [x] Inspect release set. 11 local commits since v0.81.0, `origin/master` has no others, no open PRs.
- [x] Bump version, lock and changelog; verify version and links match commits.
- [x] Run all release validation. 4,000 Python tests (20 skipped), 1,688 web tests, static checks, builds, docs and quality gates passed; live UI check passed.
- [x] Commit release-scoped paths, push and open PR. c11faaf5, #552; 11 local commits plus release commit.
- [x] Merge after PR checks pass. All six passed; merged as a8e54791.
- [x] Verify Release run, tag, release body and PyPI upload. Run 52065804624 passed.
- [x] Record release in `MEMORY.md`.
