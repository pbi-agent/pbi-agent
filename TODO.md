# Observability design only
- [x] Map current dashboard and stored telemetry to available metrics.
- [x] Draft layout, KPI definitions and investigation flow; check feasibility. Run and event fields support historical analysis; pricing coverage and streaming timings need validation.

# Observability implementation
- [x] Inspect API, trace viewer, navigation and test contracts.
- [x] Expose run percentiles, model, tool and error aggregates and trace filtering.
- [x] Build seven connected analytics views and comparison controls.
- [x] Add storage and frontend behavior tests and verify targeted suites.
- [x] Check live layout and drill-downs, run full validation and reconcile gaps.
  - Desktop and mobile Chrome: seven views, HTTP 429 → 15 matching traces, detail modal and URL. Isolated preview stopped and scratch telemetry removed.
  - 4,026 Python tests passed (20 skipped), 1,700 web tests passed; 18 dashboard tests rerun after final layout and link refinements. Typecheck, lint, Ruff, basedpyright, production build and both quality gates passed after correcting initial complexity, typing and style findings. Advisory complexity and build chunk warnings remain.
  - Deferred: finer-than-daily charts, agent filters, streaming-specific timings, forecasts, anomaly alerts and budgets. Estimated spend reflects stored pricing, not invoices.

# Meaningful call groups
- [x] Verify event identities, fallback data and trace filtering.
- [x] Aggregate by provider/model or tool and align trace queries.
- [x] Separate API and tool sections with localized descriptions and trace labels.
- [x] Test grouped metrics, failures and drill-downs; verify build and quality.
  - 11 targeted Python and 1,702 web tests passed. Fixed a test callback type error; typecheck and 34 targeted web tests passed on rerun. Ruff, basedpyright, lint, build and changed-file gate passed. Chrome verified same-model provider separation and one matching trace. Full Python suite not repeated for this focused change.

# Single-turn observability
- [x] Inspect run detail, tool intent storage, trace links and existing timeline.
- [x] Expose bounded intent-first step summaries without fetching payloads in bulk.
- [x] Build focused run page, step inspection, findings and token chart with links from traces and session views.
- [x] Test intent fallbacks, navigation and investigation flows.
- [x] Validate browser layout, full checks and production bundle.
  - Desktop and mobile Chrome with isolated fixture: matched run link, step URL restore, failure filtering/navigation, repeated inputs, on-demand tool details and model token counts. Preview stopped and cleaned up.
  - Full suites: 4,027 Python passed (20 skipped), 1,705 web passed; 80 frontend and 15 backend tests rerun after final refinements. Type checks, lint, Ruff (after formatting one helper), API regeneration, production build and both quality gates passed. Advisory complexity and chunk size warnings remain.

# Chat turn analysis links
- [x] Trace exact run identity through live and saved assistant turns.
- [x] Link each identifiable assistant turn to its run analysis.
- [x] Verify distinct turns, live updates and reload behavior, build and quality.
  - Chrome: two identical saved replies (one legacy, one explicit ID) opened distinct matching traces. Live rekey and restored timeline tests passed. Scratch server stopped and cleaned up.
  - 4,028 Python tests (20 skipped), 1,706 web tests, typecheck, lint, Ruff, basedpyright, API regeneration and production build passed. Both quality gates passed after consolidating the migration logic. Advisory complexity and chunk-size warnings remain.

# Return from analysis to exact chat answer
- [x] Inspect timeline navigation and reverse run identity.
- [x] Return scoped message anchors and link to the exact rendered answer.
- [x] Verify round trips, fallback and validation gates.
  - Chrome desktop/mobile: identified answer 8 in a long chat with identical answers, highlighted and stayed in view; Analyze run returned to the same trace. Isolated previews stopped and cleaned up.
  - Corrected initial default-scroll conflict, test lint error and three embedded BrowserToolResult tests by keeping URL parsing in SessionPage. Focused 28 tests, production build, typecheck, lint and quality gates passed. No backend changes; Python suite not repeated.

# Run shortcut
- [x] Match neighboring icon actions with a loop icon and accessible label.
- [x] Verify link, frontend checks and build.
- [x] Correct shortcut to magnifying glass and verify frontend.

# Run details
- [x] Identify overflow and cost source.
- [x] Fit tool payloads and show model step estimates.
- [x] Cover pricing and verify layout and frontend checks.
  - Desktop (1920) and mobile (375) long JSON/text payloads fit with 29px right clearance. Replaced custom grid fractions with equivalent five-column spans after lint; rebuilt and rechecked 1,708 web tests, lint, typecheck, both quality gates. Ruff and basedpyright passed.
  - Final Chrome retest at 1440 and 375: no overflow. Python: 4,028 passed, 20 skipped, 3 subtests passed.

# Model performance
- [x] Identify shared tab behavior and links.
- [x] Keep performance model-only and preserve tool navigation.
- [x] Verify tab coverage, build and frontend gates.

# Unified Models
- [x] Identify tab routing and cross-links.
- [x] Combine model charts and tables; retain performance links.
- [x] Test merged navigation and run frontend gates.

# Trace shortcut
- [x] Match Traces analysis icon to chat and verify link.
- [x] Validate frontend and rebuilt bundle.

# Consistent step details
- [x] Check payload defaults and fetch behavior.
- [x] Align initial disclosure and verify both step types.
- [x] Rebuild and run frontend checks.

# Run inspector footer
- [x] Compare footer and header details.
- [x] Remove redundant summary while preserving unique diagnostics.
- [x] Verify inspector and frontend checks.
