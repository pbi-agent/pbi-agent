# Maintainability reports

From the repository root, install the existing development tools with
`uv sync --group dev` and `bun install --frozen-lockfile`. Requires Git with
`cat-file --batch -z` support for comparisons. No credentials, saved baseline or external
quality service are needed.

| Command | Scope |
| --- | --- |
| `bun run quality` | All eligible working files |
| `bun run quality:changed` | Staged, unstaged and untracked changes against HEAD |
| `bun run quality:diff` | Changes since the merge base with local master |
| `bun run quality --base origin/master --format markdown` | Select a different ref and format |
| `bun run quality:json` | Full scan, all findings as JSON on stdout |
| `bun run quality:ci` | Compare with `QUALITY_BASE` if set; append Markdown to `GITHUB_STEP_SUMMARY` when available |

Text reports show 30 rows by default. Use `--limit 100` for more or
`bun run quality --base HEAD --format json` for all changed findings.
A diff counts only changed eligible paths, including deletions. CI compares
with the PR base or the previous push tip; manual runs default to full scans.
Only `bun run quality:ci` (`--ci`) enforces the zero-critical baseline. It fails
if any current metric in scope is critical, including tests and ambiguous matches.
Resolved or deleted findings, high and review findings do not fail the check.
The row limit affects display only. Analyzer errors also fail the Actions `test` job.
Run `bun run quality:ci --base HEAD` to check local edits, or `bun run quality:ci`
without `QUALITY_BASE` to enforce the full scan. To prevent merging on failure,
require the `test` check in the target branch ruleset.

## Interpreting results

[Configuration](../../maintainability.toml) sets source roots, exclusions,
thresholds and growth allowances. Exclusions are case-sensitive shell patterns
against repository-relative paths (`*` also matches slashes). Git-ignored
untracked files, generated API types, declarations and built assets are omitted.

- File size counts physical lines, including comments and blanks. Function size
  spans the declaration through its last line, including nested code. Python
  uses `ast` and Ruff C901; TypeScript uses ESLint complexity and its TypeScript
  syntax tree. Their scores are not interchangeable. Local lint overrides and
  inline suppressions don't change these measurements.
- TSX PascalCase functions are treated as components; `use` followed by an
  uppercase letter identifies hooks. Tests use separate size thresholds.
  Vitest suite containers provide scope, not individual function findings.
- Each limit triple gives the values **above** which review, high and critical
  begin. Findings count metrics, not distinct files or defects. A new violation
  is **new**; a higher band is a **regression**. Within high or critical, growth
  must meet both absolute and percentage allowances for size, or the point
  allowance for complexity. Smaller reductions are **improved**, returns to
  healthy or deletions are **resolved**, and remaining debt is **existing**.
- Both sides use today's config and tools. Git-detected file renames retain
  identity; functions match by scope and name. Renaming a function or moving it to a new
  module during a split can appear as resolution plus addition. Anonymous or duplicate matches are **uncertain**.
  Review them manually. Deleted rows refer to the old source location.

A large file alone is not a reason to split cohesive code.
