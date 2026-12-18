# Verification
- Newly built app on port 7488, temporary empty workspace and isolated database, Chromium via /tmp/gh488-smoke.cjs. Bootstrap succeeded on retry. Fresh toggle pressed and stored true. Empty creation omits the flag as before; first message true enables ask_user via existing runtime. Intercepted before provider call, not a live model test. Component tests verify continuation sends.
- Click off → reload off, Shift+Tab on → reload on, off again → reload off and first message false. Button width 36/36 at 1280 and 800, document 1280/1280 and 800/800. Server stopped.
- Product changes limited to SessionPage initialization, component tests, tools docs and regenerated SPA; no API, runtime or CLI changes. Omitted flag still false.
- Bun 1.4.4: test:web 971 passed; lint, typecheck, web:build (chunk size warning), docs:build passed. Ruff check and format check and basedpyright clean.
- Isolated HOME pytest initially timed out in test_tty_task_accepts_input_and_ctrl_c during parallel validation. Passed alone then full uv run pytest passed sequentially: 2612 passed, 11 skipped.

verify: pass
