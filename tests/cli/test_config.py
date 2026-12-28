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

from pbi_agent import cli, config
from pbi_agent.auth.store import build_auth_session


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

    def test_main_config_provider_delete_fails_when_profile_references_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.json"
            stderr = io.StringIO()

            with patch.dict(
                os.environ,
                {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(config_path)},
                clear=False,
            ):
                os.environ.pop("PBI_AGENT_API_KEY", None)
                os.environ.pop("XAI_API_KEY", None)
                self.assertEqual(
                    cli.main(
                        [
                            "config",
                            "providers",
                            "create",
                            "--name",
                            "OpenAI Main",
                            "--kind",
                            "openai",
                            "--api-key",
                            "saved-key",
                        ]
                    ),
                    0,
                )
                self.assertEqual(
                    cli.main(
                        [
                            "config",
                            "model-profiles",
                            "create",
                            "--name",
                            "Analysis",
                            "--provider-id",
                            "openai-main",
                        ]
                    ),
                    0,
                )

                with patch("sys.stderr", stderr):
                    rc = cli.main(["config", "providers", "delete", "openai-main"])

        self.assertEqual(rc, 2)
        self.assertIn("still references it", stderr.getvalue())

    def test_user_profile_updates_and_reset(self) -> None:
        command = ["config", "user-profile"]
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            patch.dict(
                os.environ,
                {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(Path(tmpdir) / "config.json")},
            ),
        ):
            self.assertEqual(
                cli.main(
                    [
                        "config",
                        "providers",
                        "create",
                        "--name",
                        "Main",
                        "--kind",
                        "openai",
                        "--api-key",
                        "saved-key",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(
                    [
                        "config",
                        "model-profiles",
                        "create",
                        "--name",
                        "Analysis",
                        "--provider-id",
                        "main",
                    ]
                ),
                0,
            )
            original = config.load_internal_config()
            self.assertEqual(
                cli.main(
                    [
                        *command,
                        "set",
                        "--name",
                        " Alex ",
                        "--role",
                        "Engineer",
                        "--about",
                        "Builds tools",
                        "--instructions",
                        "Ask first",
                    ]
                ),
                0,
            )
            with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(
                    cli.main([*command, "set", "--preferred-name", " Alex "]), 0
                )
                self.assertEqual(stdout.getvalue(), "User profile unchanged.\n")
            with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(
                    cli.main(
                        [*command, "set", "--preferences", "Be brief", "--role", ""]
                    ),
                    0,
                )
                self.assertEqual(
                    stdout.getvalue(),
                    "Updated user profile: preferences.\nCleared user profile: role.\n"
                    "Verify with: pbi-agent config user-profile show\n",
                )
            with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(cli.main([*command, "show"]), 0)
            self.assertEqual(
                stdout.getvalue().splitlines(),
                [
                    "Preferred name (--name): Alex",
                    "Role (--role): (not set)",
                    "About (--about): Builds tools",
                    "Preferences (--preferences): Be brief",
                    "Global instructions (--instructions): Ask first",
                    "",
                    "Edit with: pbi-agent config user-profile set --help",
                ],
            )
            self.assertEqual(cli.main([*command, "reset", "--yes"]), 0)
            self.assertEqual(config.load_internal_config(), original)

    def test_user_profile_discovery(self) -> None:
        command = ["config", "user-profile"]
        with patch("sys.stdout", new_callable=io.StringIO) as stdout:
            self.assertEqual(cli.main(command), 0)
        for action in ("show", "set", "reset"):
            self.assertIn(action, stdout.getvalue())
        with (
            patch("sys.stdout", new_callable=io.StringIO) as stdout,
            self.assertRaises(SystemExit) as result,
        ):
            cli.main([*command, "set", "--help"])
        self.assertEqual(result.exception.code, 0)
        help_text = " ".join(stdout.getvalue().split())
        for phrase in (
            "trimmed",
            "How to reply: style and format",
            "How to act: rules across workspaces",
            "Neither automatically overrides the other",
            'pbi-agent config user-profile set --preferences "Keep answers brief."',
            'pbi-agent config user-profile set --instructions "Ask before committing."',
            "I build developer tools",
            "12,000 characters",
            "--instructions-file",
        ):
            self.assertIn(phrase, help_text)

    def test_profile_instruction_sources(self) -> None:
        command = ["config", "user-profile"]
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            patch.dict(
                os.environ,
                {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(Path(tmpdir) / "config.json")},
            ),
        ):
            rules = Path(tmpdir) / "rules.txt"
            rules.write_text("  Café\nRole: test\n", encoding="utf-8")
            args = [*command, "set", "--instructions-file"]
            self.assertEqual(cli.main([*args, str(rules)]), 0)
            with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(cli.main([*command, "show"]), 0)
            self.assertIn(
                "Global instructions (--instructions):\n  Café\n  Role: test\n",
                stdout.getvalue(),
            )
            original = config.load_internal_config()
            with self.assertRaises(SystemExit) as conflict:
                cli.main([*args, "-", "--instructions", "other"])
            self.assertEqual(conflict.exception.code, 2)
            rules.write_bytes(b"\xff")
            for path in (rules, Path(tmpdir) / "missing"):
                self.assertEqual(cli.main([*args, str(path), "--role", "changed"]), 2)
                self.assertEqual(config.load_internal_config(), original)
            for value in ("Ask first", ""):
                with patch("sys.stdin", io.StringIO(value)):
                    self.assertEqual(cli.main([*args, "-"]), 0)
                self.assertEqual(
                    config.load_internal_config().user_profile.instructions, value
                )

    def test_user_profile_flag_suggestion(self) -> None:
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit) as error,
        ):
            cli.main(["config", "user-profile", "set", "--global-instructions=private"])
        self.assertEqual(error.exception.code, 2)
        self.assertIn("usage: pbi-agent config user-profile set", stderr.getvalue())
        self.assertIn("Did you mean --instructions?", stderr.getvalue())
        self.assertNotIn("private", stderr.getvalue())

    def test_user_profile_argument_hints(self) -> None:
        for options, hint in (
            (["name", "private"], "Did you mean --name NAME?"),
            (["--name", "Ada", "private"], "Quote values that contain spaces."),
            (["private"], "Each value needs an option, e.g. --name NAME."),
            (["preferred_name", "private"], "Did you mean --preferred-name NAME?"),
            (["--email", "private"], "Available options: --name, --role, --about,"),
            (["--name", "private", "--name", "private"], "can only be used once"),
            (["--name", "", "--preferred-name", "private"], "can only be used once"),
            (["--preferences", "--brief"], '--preferences="--value"'),
            (["--pref", "private"], "Did you mean --preferences?"),
        ):
            with (
                self.subTest(options=options),
                patch("sys.stderr", new_callable=io.StringIO) as stderr,
                self.assertRaises(SystemExit) as error,
            ):
                cli.main(["config", "user-profile", "set", *options])
            self.assertEqual(error.exception.code, 2)
            self.assertIn(hint, stderr.getvalue())
            self.assertNotIn("private", stderr.getvalue())

    def test_config_choice_suggestions(self) -> None:
        for args, hint in (
            (["user", "show"], "Did you mean user-profile?"),
            (["profile", "show"], "Did you mean user-profile or model-profiles?"),
            (["profiles", "list"], "Did you mean model-profiles?"),
            (["provider", "list"], "Did you mean providers?"),
            (["user-profile", "get"], "Did you mean show?"),
            (["user-profile", "update"], "Did you mean set?"),
            (["model-profiles", "get"], "Did you mean list?"),
            (["zzz"], "computer, providers, model-profiles)."),
        ):
            with (
                self.subTest(args=args),
                patch("sys.stderr", new_callable=io.StringIO) as stderr,
                self.assertRaises(SystemExit) as error,
            ):
                cli.main(["config", *args])
            self.assertEqual(error.exception.code, 2)
            self.assertIn(hint, stderr.getvalue())

    def test_user_profile_files_and_json(self) -> None:
        command = ["config", "user-profile"]
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            patch.dict(
                os.environ,
                {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(Path(tmpdir) / "config.json")},
            ),
        ):
            about = Path(tmpdir) / "about.txt"
            about.write_text("Café\nowner\n", encoding="utf-8")
            with patch("sys.stdin", io.StringIO("Be brief\n")):
                self.assertEqual(
                    cli.main(
                        [
                            *command,
                            "set",
                            "--about-file",
                            str(about),
                            "--preferences-file",
                            "-",
                            "--role=--lead",
                        ]
                    ),
                    0,
                )
            with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(cli.main([*command, "show", "--json"]), 0)
            self.assertEqual(
                json.loads(stdout.getvalue()),
                {
                    "preferred_name": "",
                    "role": "--lead",
                    "about": "Café\nowner",
                    "preferences": "Be brief",
                    "instructions": "",
                },
            )
            about.write_bytes(b"\xff")
            for options, message in (
                (["--about-file", str(about)], "not valid UTF-8"),
                (["--about-file", str(Path(tmpdir) / "missing")], "file not found"),
                (["--about-file", "-", "--instructions-file", "-"], "Only one field"),
            ):
                with (
                    self.subTest(options=options),
                    patch("sys.stderr", new_callable=io.StringIO) as stderr,
                ):
                    self.assertEqual(cli.main([*command, "set", *options]), 2)
                self.assertIn(message, stderr.getvalue())
                self.assertNotIn("Errno", stderr.getvalue())
                self.assertNotIn("codec", stderr.getvalue())

    def test_user_profile_stream_encodings(self) -> None:
        command = ["config", "user-profile"]
        update = [*command, "set", "--about-file", "-"]
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            patch.dict(
                os.environ,
                {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(Path(tmpdir) / "config.json")},
            ),
        ):
            text = "Café 東京"
            with patch(
                "sys.stdin",
                io.TextIOWrapper(io.BytesIO(text.encode()), encoding="latin-1"),
            ):
                self.assertEqual(cli.main(update), 0)
            with (
                patch(
                    "sys.stdin",
                    io.TextIOWrapper(io.BytesIO(b"\xff"), encoding="latin-1"),
                ),
                patch("sys.stderr", new_callable=io.StringIO) as stderr,
            ):
                self.assertEqual(cli.main(update), 2)
                self.assertIn("not valid UTF-8", stderr.getvalue())
            output = io.BytesIO()
            with patch(
                "sys.stdout",
                io.TextIOWrapper(output, encoding="ascii", write_through=True),
            ):
                self.assertEqual(cli.main([*command, "show", "--json"]), 0)
                self.assertEqual(json.loads(output.getvalue())["about"], text)

    def test_user_profile_reset_requires_confirmation(self) -> None:
        command = ["config", "user-profile"]

        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        with (
            tempfile.TemporaryDirectory() as tmpdir,
            patch.dict(
                os.environ,
                {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(Path(tmpdir) / "config.json")},
            ),
        ):
            self.assertEqual(cli.main([*command, "set", "--name", "Alex"]), 0)
            for stdin, code, name in (
                (io.StringIO("y\n"), 2, "Alex"),
                (Terminal("\n"), 0, "Alex"),
                (Terminal(""), 0, "Alex"),
                (Terminal("y\n"), 0, ""),
                (io.StringIO(""), 0, ""),
            ):
                with patch("sys.stdin", stdin):
                    self.assertEqual(cli.main([*command, "reset"]), code)
                self.assertEqual(
                    config.load_internal_config().user_profile.preferred_name, name
                )

    def test_user_profile_invalid_set_preserves_profile(self) -> None:
        command = ["config", "user-profile", "set"]
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            patch.dict(
                os.environ,
                {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(Path(tmpdir) / "config.json")},
            ),
        ):
            self.assertEqual(cli.main([*command, "--name", "Alex"]), 0)
            for options, message in (
                ([], "Pass at least one field"),
                (
                    [
                        "--name",
                        "x" * (config.USER_PROFILE_PREFERRED_NAME_MAX_LENGTH + 1),
                    ],
                    "must be 200 characters or fewer (got 201).",
                ),
                (["--name", "Ada\nLee"], "Preferred name must be a single line."),
                (["--role", "Lead\nDev"], "Role must be a single line."),
            ):
                with (
                    self.subTest(options=options),
                    patch("sys.stderr", new_callable=io.StringIO) as stderr,
                ):
                    self.assertEqual(cli.main([*command, *options]), 2)
                    self.assertIn("Error:", stderr.getvalue())
                    self.assertIn(message, stderr.getvalue())
                    self.assertEqual(
                        config.load_internal_config().user_profile.preferred_name,
                        "Alex",
                    )

    def test_main_config_maintenance_show_and_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.json"
            stdout = io.StringIO()
            with (
                patch.dict(
                    os.environ,
                    {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(config_path)},
                    clear=False,
                ),
                patch("pbi_agent.cli.entrypoint.run_startup_maintenance"),
                patch("sys.stdout", stdout),
            ):
                self.assertEqual(
                    cli.main(
                        [
                            "config",
                            "maintenance",
                            "set",
                            "--retention-days",
                            "14",
                        ]
                    ),
                    0,
                )
                self.assertEqual(cli.main(["config", "maintenance", "show"]), 0)

            output = stdout.getvalue()
            self.assertIn("Updated maintenance retention to 14 days.", output)
            self.assertIn("retention_days: 14", output)

    def test_main_config_maintenance_rejects_invalid_retention(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.json"
            stderr = io.StringIO()
            with (
                patch.dict(
                    os.environ,
                    {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(config_path)},
                    clear=False,
                ),
                patch("pbi_agent.cli.entrypoint.run_startup_maintenance"),
                patch("sys.stderr", stderr),
            ):
                self.assertEqual(
                    cli.main(
                        [
                            "config",
                            "maintenance",
                            "set",
                            "--retention-days",
                            "0",
                        ]
                    ),
                    2,
                )

            self.assertIn(
                "Maintenance retention days must be at least 1", stderr.getvalue()
            )

    def _run_config(self, *args: str) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch("pbi_agent.cli.entrypoint.run_startup_maintenance"),
            patch("sys.stdout", stdout),
            patch("sys.stderr", stderr),
        ):
            code = cli.main(["config", *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_main_config_computer_set_and_show(self) -> None:
        missing = {"missing_permissions": ["Accessibility"], "host_app": "iTerm"}
        ready = {"missing_permissions": [], "host_app": "iTerm"}
        code, output, _ = self._run_config(
            *("computer", "set", "--full-screen", "off"),
            *("--blocked-apps", "Bank, Messages"),
        )
        self.assertEqual(code, 0)
        self.assertEqual(output, "full_screen: off\nblocked_apps: Bank, Messages\n")

        # A single option leaves the other alone.
        _, output, _ = self._run_config("computer", "set", "--full-screen", "on")
        self.assertEqual(output, "full_screen: on\nblocked_apps: Bank, Messages\n")

        with patch("pbi_agent.computer.is_supported", return_value=True):
            for status, expected in (
                (missing, "desktop: iTerm still needs Accessibility"),
                (ready, "desktop: ready"),
            ):
                with patch("pbi_agent.cli.config.desktop_status", return_value=status):
                    _, output, _ = self._run_config("computer", "show")
                self.assertIn(expected, output)
        with patch("pbi_agent.computer.is_supported", return_value=False):
            _, output, _ = self._run_config("computer", "show")
        self.assertIn("not supported here", output)

    def test_main_config_computer_set_needs_an_option(self) -> None:
        code, _, error = self._run_config("computer", "set")

        self.assertEqual(code, 2)
        self.assertIn("Pass --full-screen or --blocked-apps.", error)

    def test_main_config_providers_auth_login_runs_browser_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.json"

            with patch.dict(
                os.environ,
                {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(config_path)},
                clear=False,
            ):
                self.assertEqual(
                    cli.main(
                        [
                            "config",
                            "providers",
                            "create",
                            "--name",
                            "OpenAI ChatGPT",
                            "--kind",
                            "chatgpt",
                        ]
                    ),
                    0,
                )
                session = build_auth_session(
                    provider_id="openai-chatgpt",
                    backend="openai_chatgpt",
                    access_token="access-token",
                    refresh_token="refresh-token",
                    account_id="acct_browser",
                    email="browser@example.com",
                )
                with patch(
                    "pbi_agent.cli.config.run_provider_browser_auth_flow",
                    return_value=Mock(session=session),
                ) as mock_login:
                    rc = cli.main(
                        [
                            "config",
                            "providers",
                            "auth-login",
                            "openai-chatgpt",
                            "--method",
                            "browser",
                        ]
                    )

        self.assertEqual(rc, 0)
        mock_login.assert_called_once()
        self.assertEqual(mock_login.call_args.kwargs["provider_kind"], "chatgpt")
        self.assertEqual(mock_login.call_args.kwargs["provider_id"], "openai-chatgpt")
        self.assertEqual(mock_login.call_args.kwargs["auth_mode"], "chatgpt_account")

    def test_main_config_providers_auth_login_runs_device_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.json"

            with patch.dict(
                os.environ,
                {"PBI_AGENT_INTERNAL_CONFIG_PATH": str(config_path)},
                clear=False,
            ):
                self.assertEqual(
                    cli.main(
                        [
                            "config",
                            "providers",
                            "create",
                            "--name",
                            "OpenAI ChatGPT",
                            "--kind",
                            "chatgpt",
                        ]
                    ),
                    0,
                )
                session = build_auth_session(
                    provider_id="openai-chatgpt",
                    backend="openai_chatgpt",
                    access_token="access-token",
                    refresh_token="refresh-token",
                    account_id="acct_device",
                    email="device@example.com",
                )
                with patch(
                    "pbi_agent.cli.config.run_provider_device_auth_flow",
                    return_value=Mock(session=session),
                ) as mock_login:
                    rc = cli.main(
                        [
                            "config",
                            "providers",
                            "auth-login",
                            "openai-chatgpt",
                            "--method",
                            "device",
                        ]
                    )

        self.assertEqual(rc, 0)
        mock_login.assert_called_once()
        self.assertEqual(mock_login.call_args.kwargs["provider_kind"], "chatgpt")
        self.assertEqual(mock_login.call_args.kwargs["provider_id"], "openai-chatgpt")
        self.assertEqual(mock_login.call_args.kwargs["auth_mode"], "chatgpt_account")
