from __future__ import annotations

import pytest

from pbi_agent.computer.host_app import _host_app, host_app

PYTHON = (
    "/opt/Python.framework/Versions/3.12/Resources/Python.app/Contents/MacOS/Python"
)


@pytest.mark.parametrize(
    ("parents", "expected"),
    [
        (
            [
                PYTHON,
                "/bin/zsh",
                "login",
                "/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal",
            ],
            "Terminal",
        ),
        (
            [
                "/bin/zsh",
                "/Applications/Zed Editor.app/Contents/Frameworks/Zed Helper.app"
                "/Contents/MacOS/Zed Helper",
            ],
            "Zed Editor",
        ),
        ([PYTHON, "tmux: server"], ""),
    ],
)
def test_names_the_outermost_app(parents: list[str], expected: str) -> None:
    processes = {
        pid: (pid + 1 if pid < len(parents) else 1, command)
        for pid, command in enumerate(parents, 1)
    }
    processes[1] = (2 if len(parents) > 1 else 0, parents[0])

    assert _host_app(processes, 1) == expected


def test_only_macos_has_a_host_app(monkeypatch) -> None:
    monkeypatch.setattr("sys.platform", "win32")

    assert host_app() == ""
