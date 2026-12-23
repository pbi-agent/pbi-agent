from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from pbi_agent import cli
from pbi_agent.agent.session.shared import COMPACTION_MARKER, COMPACTION_SUMMARY_PREFIX
from pbi_agent.config import (
    DEFAULT_MODEL,
)
from pbi_agent.session_store import SessionStore


class DefaultWebCommandTests(unittest.TestCase):
    _OAUTH_URL = (
        "https://auth.openai.com/oauth/authorize?"
        "response_type=code&client_id=app_EMoamEEZ73f0CkXaXp7hrann"
        "&redirect_uri=http%3A%2F%2Flocalhost%3A1455%2Fauth%2Fcallback"
        "&scope=openid+profile+email+offline_access"
        "&state=abc123&originator=opencode"
    )

    def _settings(self, *, verbose: bool = False) -> Mock:
        return Mock(
            verbose=verbose,
            provider="openai",
            api_key="test-key",
            responses_url="https://api.openai.com/v1/responses",
            generic_api_url="https://openrouter.ai/api/v1/chat/completions",
            model="gpt-5",
            sub_agent_model="gpt-5-mini",
            max_tokens=16384,
            reasoning_effort="medium",
            max_tool_workers=4,
            max_retries=3,
            compact_threshold=200000,
            service_tier=None,
        )

    def test_main_run_with_session_id_uses_current_runtime_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            db_path = tmp_path / "sessions.db"
            config_path = tmp_path / "config.json"
            config_path.write_text("{}", encoding="utf-8")
            with SessionStore(db_path=db_path) as store:
                session_id = store.create_session(
                    "/tmp/project", "xai", "grok-4", "saved xai session"
                )

            with (
                patch.dict(
                    os.environ,
                    {
                        "PBI_AGENT_SESSION_DB_PATH": str(db_path),
                        "PBI_AGENT_INTERNAL_CONFIG_PATH": str(config_path),
                        "PBI_AGENT_PROVIDER": "openai",
                        "PBI_AGENT_MODEL": DEFAULT_MODEL,
                        "OPENAI_API_KEY": "openai-key",
                    },
                    clear=False,
                ),
                patch("pbi_agent.config.load_dotenv"),
                patch("pbi_agent.cli.entrypoint.configure_logging"),
                patch(
                    "pbi_agent.cli.entrypoint._handle_run_command", return_value=0
                ) as mock_run,
            ):
                rc = cli.main(["run", "--prompt", "hello", "--session-id", session_id])

        self.assertEqual(rc, 0)
        args, runtime = mock_run.call_args.args
        self.assertEqual(args.session_id, session_id)
        self.assertEqual(runtime.settings.provider, "openai")
        self.assertEqual(runtime.settings.model, DEFAULT_MODEL)
        self.assertIsNone(runtime.profile_id)

    def test_main_run_with_session_id_uses_saved_session_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            db_path = tmp_path / "sessions.db"
            config_path = tmp_path / "config.json"
            config_path.write_text("{}", encoding="utf-8")
            saved_project = tmp_path / "saved-project"
            saved_project.mkdir()
            caller_project = tmp_path / "caller-project"
            caller_project.mkdir()
            with SessionStore(db_path=db_path) as store:
                session_id = store.create_session(
                    str(saved_project),
                    "xai",
                    "grok-4",
                    "saved xai session",
                    root_path=str(saved_project),
                )

            original_cwd = Path.cwd()
            try:
                os.chdir(caller_project)
                with (
                    patch.dict(
                        os.environ,
                        {
                            "PBI_AGENT_SESSION_DB_PATH": str(db_path),
                            "PBI_AGENT_INTERNAL_CONFIG_PATH": str(config_path),
                            "PBI_AGENT_PROVIDER": "openai",
                            "PBI_AGENT_MODEL": DEFAULT_MODEL,
                            "OPENAI_API_KEY": "openai-key",
                        },
                        clear=False,
                    ),
                    patch("pbi_agent.config.load_dotenv"),
                    patch("pbi_agent.cli.entrypoint.configure_logging"),
                    patch(
                        "pbi_agent.cli.entrypoint._handle_run_command", return_value=0
                    ) as mock_run,
                ):
                    rc = cli.main(
                        ["run", "--prompt", "hello", "--session-id", session_id]
                    )
            finally:
                os.chdir(original_cwd)

        self.assertEqual(rc, 0)
        args, runtime = mock_run.call_args.args
        self.assertEqual(args.session_id, session_id)
        # Exact case matters: macOS temp dirs contain ``.../T/tmp...`` and the
        # store's ``directory`` key is lowercased.
        self.assertEqual(Path(args.project_dir), saved_project)
        self.assertEqual(runtime.settings.provider, "openai")
        self.assertEqual(runtime.settings.model, DEFAULT_MODEL)

    def test_main_run_with_nonexistent_session_id_exits_with_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            db_path = tmp_path / "sessions.db"
            config_path = tmp_path / "config.json"
            config_path.write_text("{}", encoding="utf-8")
            SessionStore(db_path=db_path).close()

            with (
                patch.dict(
                    os.environ,
                    {
                        "PBI_AGENT_SESSION_DB_PATH": str(db_path),
                        "PBI_AGENT_INTERNAL_CONFIG_PATH": str(config_path),
                    },
                    clear=False,
                ),
                patch("pbi_agent.config.load_dotenv"),
            ):
                stderr = io.StringIO()
                with patch("sys.stderr", stderr):
                    rc = cli.main(
                        ["run", "--prompt", "hello", "--session-id", "nonexistent-id"]
                    )

        self.assertEqual(rc, 1)
        self.assertIn("not found", stderr.getvalue())


class SessionHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch("pbi_agent.cli.entrypoint.run_startup_maintenance"))
        self.title = "A session title that is longer than 24 characters"
        with SessionStore() as store:
            self.local = store.create_session(
                str(Path.cwd()), "xai", "model", self.title
            )
            self.other = store.create_session("/other", "xai", "model", "Other")
            store.add_message(self.local, "assistant", COMPACTION_MARKER)
            store.add_message(
                self.local, "assistant", COMPACTION_SUMMARY_PREFIX + " hidden"
            )
            store.add_message(self.local, "user", "hidden", is_local_command=True)
            store.add_message(self.local, "system", "hidden")
            store.add_message(self.local, "user", "Straße 50%_off")
            store.add_observability_event(
                run_session_id="run",
                session_id=self.local,
                step_index=1,
                event_type="tool_call",
                tool_name="read_file",
                tool_input={"path": "test"},
                tool_output="hidden",
            )
            store.add_message(self.local, "assistant", "STRASSE\nDone")
            store.add_message(self.other, "user", "Strasse 50AAoff")

    def sessions(self, *args: str) -> str:
        output = io.StringIO()
        with patch("sys.stdout", output):
            self.assertEqual(cli.main(["sessions", *args]), 0)
        return output.getvalue()

    def test_list_full_titles_and_legacy_table(self) -> None:
        legacy = self.sessions()
        self.assertIn("Tokens", legacy)
        self.assertIn(self.title[:21] + "...", legacy)
        self.assertEqual(self.sessions("list"), f"{self.local}  {self.title}\n")
        rows = json.loads(
            self.sessions("list", "--all-dirs", "--limit", "-1", "--json")
        )
        self.assertEqual(
            rows,
            [
                {"session_id": self.other, "title": "Other"},
                {"session_id": self.local, "title": self.title},
            ],
        )
        self.assertEqual(
            json.loads(self.sessions("--json", "list", "--limit", "0")), []
        )

    def test_show_only_conversation_unless_tools_requested(self) -> None:
        self.assertEqual(
            self.sessions("show", self.local),
            "User: Straße 50%_off\n\nAssistant: STRASSE\nDone\n",
        )
        rows = json.loads(
            self.sessions("show", self.local, "--include-tools", "--json")
        )
        self.assertEqual([row["role"] for row in rows], ["user", "tool", "assistant"])
        self.assertEqual(rows[1]["input"], {"path": "test"})
        self.assertEqual(rows[1]["output"], "hidden")
        self.assertIn(
            "Tool: read_file", self.sessions("show", self.local, "--include-tools")
        )

    def test_search_scopes_literal_text_and_limits_matching_messages(self) -> None:
        rows = json.loads(self.sessions("search", "strasse", "--json"))
        self.assertEqual([row["role"] for row in rows], ["assistant", "user"])
        self.assertEqual(json.loads(self.sessions("search", "hidden", "--json")), [])
        self.assertEqual(
            self.sessions("search", "%_", "--all-dirs", "--limit", "1"),
            f"{self.local}  {self.title}\nUser: Straße 50%_off\n",
        )
        self.assertEqual(
            self.sessions("search", "strasse", "--session-id", self.other),
            self.sessions("search", "strasse", "--all-dirs", "--limit", "1"),
        )
        self.assertIn(
            self.other, self.sessions("search", "strasse", "--session-id", self.other)
        )

    def test_search_limit_uses_original_message_time_after_fork(self) -> None:
        with SessionStore() as store:
            with patch("pbi_agent.storage.messages.now_iso") as now:
                now.return_value = "2026-01-01T00:00:00+00:00"
                first = store.add_message(self.local, "user", "older match")
                now.return_value = "2026-01-02T00:00:00+00:00"
                store.add_message(self.local, "assistant", "newer match")
            store.fork_session(self.local, first)

        rows = json.loads(self.sessions("search", "match", "--limit", "1", "--json"))
        self.assertEqual([row["content"] for row in rows], ["newer match"])

    def test_invalid_queries_report_errors_on_stderr(self) -> None:
        for args in (
            ["show", "missing"],
            ["search", "foo", "--session-id", "missing"],
            ["search", " "],
        ):
            with (
                self.subTest(args=args),
                patch("sys.stdout", io.StringIO()) as out,
                patch("sys.stderr", io.StringIO()) as err,
            ):
                self.assertEqual(cli.main(["sessions", *args, "--json"]), 1)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("Error:", err.getvalue())
