No findings.

### Findings

No findings.

### Overall Correctness

- `overall_correctness: patch is correct`
- `overall_explanation: The foreground registry is kept apart from everything the model sees: list(), get(), running_count(), the capacity check, on_finished and the background_task tool are unchanged, and output()/find() are only called from the web layer. Shell tracking is gated, its errors are suppressed, and a single try/finally finishes the task on every exit path. adopt(foreground=) moves the same object under the lock, so the yield handoff keeps one row and one id. The ticker and the registry take the manager lock without nesting and notify outside it, and schema, generated types and panel agree on mode and last_activity_at. The remaining Stop race build.md notes (an interrupt set between the loop's last interrupt check and adopt() is lost and needs a second click) is a sub-millisecond window that is documented and accepted.`
- `overall_confidence_score: 0.8`
