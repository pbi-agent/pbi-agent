- [x] Check localization scope and assumptions against frontend code.
- [x] Assess proposed approach, effort and scope gaps. String count remains an estimate; recommend a timed pilot.

## Phase 1 — Foundation
- [x] Map settings and navigation surfaces and provider wiring.
- [x] Add typed catalogs, detection, persistence and live switching.
- [x] Localize appearance preferences and primary navigation.
- [x] Test detection, preference and live UI behavior.
- [x] Verify frontend, build and quality gates. 1,655 tests, lint, types, build and quality passed. Chrome confirmed French persisted after reload. Build warned about large chunks.

## Phase 2 — Migration (deferred)
- [ ] Translate remaining settings panels and dialogs.
- [ ] Translate session and workspace UI without changing agent prompts or user content.
- [ ] Translate board, dashboard and schedules.
- [ ] Use the selected locale for plurals, dates and numbers.

## Phase 3 — Quality (deferred)
- [ ] Enforce catalog completeness and guard against new hardcoded UI strings in CI.
- [ ] Verify language switching and English fallback across all screens.
- [ ] Review French text and layouts on narrow and desktop viewports.

## Phase 4 — Optional backend (deferred)
- [ ] Replace English error matching with stable error codes.
- [ ] Localize user-facing server messages and command descriptions.

## Phase 1 — Advisor review
- [x] Obtain independent review of the Phase 1 implementation.
- [x] Resolve relevant findings and verify regression coverage. French search now ignores accents; 4 targeted tests passed.
- [x] Confirm advisor acceptance. Approved after re-review; cross-tab sync outside scope.
- [x] Verify full frontend suite, lint, types, build and quality after search change. Passed (1,656 tests); build warned about large chunks.
- [x] Commit approved Phase 1 locally.
