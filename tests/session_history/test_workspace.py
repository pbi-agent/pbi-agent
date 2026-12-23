from __future__ import annotations

import pytest


@pytest.mark.parametrize(
    ("directory_key", "expected_directory", "expected_root"),
    [
        (None, "/users/me/project", "/Users/Me/Project"),
        ("/USERS/ME/PROJECT", "/USERS/ME/PROJECT", "/Users/Me/Project"),
        ("/users/me/other", "/users/me/other", None),
    ],
)
def test_create_session_records_case_preserved_root_for_own_workspace(
    monkeypatch: pytest.MonkeyPatch,
    directory_key: str | None,
    expected_directory: str,
    expected_root: str | None,
) -> None:
    from pathlib import Path
    from types import SimpleNamespace

    from pbi_agent.agent.session import history
    from pbi_agent.workspace_context import workspace_context_from_root

    context = workspace_context_from_root(
        Path("/"), key="/Users/Me/Project", display_path="/Users/Me/Project"
    )
    monkeypatch.setattr(history, "current_workspace_context", lambda: context)
    calls: list[dict[str, object]] = []

    class _Store:
        def create_session(self, **kwargs: object) -> str:
            calls.append(kwargs)
            return "session-1"

    runtime = SimpleNamespace(
        settings=SimpleNamespace(provider="openai", model="gpt-5"),
        provider_id=None,
        profile_id=None,
    )

    session_id = history._create_session(  # pyright: ignore[reportPrivateUsage]
        _Store(),  # pyright: ignore[reportArgumentType]
        runtime,  # pyright: ignore[reportArgumentType]
        directory_key=directory_key,
    )

    assert session_id == "session-1"
    assert calls[0]["directory"] == expected_directory
    assert calls[0]["root_path"] == expected_root
