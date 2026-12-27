- [x] Check localization scope and assumptions against frontend code.
- [x] Assess proposed approach, effort and scope gaps. String count remains an estimate; recommend a timed pilot.

## Phase 1 — Foundation
- [x] Map settings and navigation surfaces and provider wiring.
- [x] Add typed catalogs, detection, persistence and live switching.
- [x] Localize appearance preferences and primary navigation.
- [x] Test detection, preference and live UI behavior.
- [x] Verify frontend, build and quality gates. 1,655 tests, lint, types, build and quality passed. Chrome confirmed French persisted after reload. Build warned about large chunks.

## Phase 2 — Migration
- [x] Inventory static UI, dynamic messages and locale helpers.
- [x] Translate remaining settings panels and dialogs.
- [x] Translate session and workspace UI without changing agent prompts or user content.
- [x] Translate board, dashboard and schedules.
- [x] Use the selected locale for plurals, dates and numbers.
- [x] Verify French UI and bundle: Chrome mock profile, provider dialog, board and schedules. All 1,570 keys and placeholders match. Python checks passed (4,000 passed, 20 skipped). Fixed 3 host locale test expectations; 66 targeted checks passed.
- [x] Obtain advisor review. Full web rerun passed (1,660); advisor requested changes for live updates and French labels.
- [x] Fix stale timeline, workspace, profile, Markdown and Git link labels.
- [x] Correct stage names, plural forms and untranslated fallbacks.
- [x] Exercise mounted language changes and request advisor re-review. Advisor approved after all seven findings resolved; 99 targeted tests passed.
- [x] Confirm full frontend rerun and final gates after review. 1,664 tests, lint, types, production build and both quality gates passed. Non-blocking CSS ::highlight and chunk size warnings.
- [x] Commit approved Phase 2 locally.

## Phase 3 — Quality
- [x] Inspect CI coverage and untranslated UI exceptions.
- [x] Enforce catalog completeness and guard against new hardcoded UI strings in CI.
- [x] Verify language switching and English fallback across all screens. 58 targeted tests passed after using stable dashboard metric keys.
- [x] Review French text and layouts on narrow and desktop viewports. Checked 320, 375 and 1280px on fixtures; fixed wrong labels, breakable punctuation and clipped board and schedule headers.
- [x] Verify frontend and quality gates, then obtain advisor approval. Advisor requested changes, then approved the code on re-review.
- [x] Resolve review findings and revalidate. Lint guard covers getters, functions and toasts; hook statuses and labels fixed. Web tests, lint, types, build and both quality gates passed.
- [x] Remove the temporary preview server and commit approved Phase 3 locally.

## Phase 4 — Optional backend (deferred)
- [ ] Replace English error matching with stable error codes.
- [ ] Localize user-facing server messages and command descriptions.

## Phase 1 — Advisor review
- [x] Obtain independent review of the Phase 1 implementation.
- [x] Resolve relevant findings and verify regression coverage. French search now ignores accents; 4 targeted tests passed.
- [x] Confirm advisor acceptance. Approved after re-review; cross-tab sync outside scope.
- [x] Verify full frontend suite, lint, types, build and quality after search change. Passed (1,656 tests); build warned about large chunks.
- [x] Commit approved Phase 1 locally.
