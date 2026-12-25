"""The real helper on a real Windows desktop, with a small program of our own.

The simulated tests cover the rules. These show that Windows agrees.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from pbi_agent.computer.session import ComputerSession

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

ROOT = Path(__file__).parents[2]
TITLE = "pbi-agent live test"
FORM = "pbi-agent live form"
_PYTHON = (sys.executable, "-m", "tests.computer.windows_app")


class Program:
    def __init__(self, command: tuple[str, ...] = _PYTHON) -> None:
        self.process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._events: queue.Queue[dict[str, Any]] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.window = self.wait_for("ready").get("window", 0)

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._events.put(json.loads(line))

    def wait_for(
        self, event: str, accept: Callable[[dict[str, Any]], bool] = lambda _: True
    ) -> dict[str, Any]:
        """The next such event; earlier ones are dropped."""
        while True:
            found = self._events.get(timeout=20)
            if found["event"] == event and accept(found):
                return found


class Computer:
    def __init__(self) -> None:
        self.stops: list[float] = []
        self._session = ComputerSession(lambda: self.stops.append(time.monotonic()))

    def __call__(self, *actions: dict[str, Any], **target: Any) -> dict[str, Any]:
        result = self._session.run(
            {"actions": list(actions), **target},
            full_screen=True,
            blocked_apps=(),
            timeout=60,
            interrupted=lambda: False,
        )
        assert "error" not in result, result["error"]
        return result

    def close(self) -> None:
        self._session.close()


@pytest.fixture(scope="module")
def program() -> Iterator[Program]:
    program = Program()
    yield program
    program.process.kill()


@pytest.fixture
def form() -> Iterator[Program]:
    """Windows Forms, by way of the PowerShell that every Windows has."""
    shell = Path(os.environ["SYSTEMROOT"], "System32/WindowsPowerShell/v1.0")
    script = Path(__file__).with_name("windows_forms_app.ps1")
    options = ("-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File")
    form = Program((str(shell / "powershell.exe"), *options, str(script)))
    yield form
    form.process.kill()


@pytest.fixture(scope="module")
def computer(program: Program) -> Iterator[Computer]:
    computer = Computer()
    try:
        computer({"type": "list_apps"})
    except AssertionError as exc:
        computer.close()
        if "locked" in str(exc):
            pytest.skip("needs an interactive desktop")
        raise
    yield computer
    computer.close()


def background(computer: Computer, *actions: dict[str, Any]) -> dict[str, Any]:
    return computer(*actions, app="python", window=TITLE)


def element(computer: Computer, role: str) -> dict[str, Any]:
    found = background(computer, {"type": "find"})["elements"]
    return next(item for item in found if item["role"] == role)


def test_a_window_can_be_seen(computer: Computer) -> None:
    result = background(computer, {"type": "screenshot"})
    image = result["images"][0]
    assert result["window"] == TITLE
    assert base64.b64decode(image["data"]).startswith(b"\xff\xd8\xff")
    # The window is 500 x 400 with its invisible borders.
    assert 480 <= image["width"] <= 500 and 385 <= image["height"] <= 400


def test_the_other_way_to_take_a_picture_agrees(program: Program) -> None:
    from pbi_agent.computer.windows import composed, win32

    win32.user32.SetThreadDpiAwarenessContext(-4)
    picture = composed.window_pixels(program.window)
    if picture is None:
        pytest.skip("Windows.Graphics.Capture is not available")
    width, height, pixels = picture
    outer = win32.window_rect(program.window)
    assert outer is not None
    assert outer.width - 30 <= width <= outer.width
    # The window is light, and has no black areas.
    middle = (height // 2 * width + width // 2) * 4
    assert min(pixels[middle : middle + 3]) > 200


def test_clicks_land_where_the_screenshot_showed(
    computer: Computer, program: Program
) -> None:
    background(computer, {"type": "screenshot"})
    background(
        computer, *({"type": "click", "x": 300 + d, "y": 250 + d} for d in (0, 9))
    )
    first, second = program.wait_for("mouse"), program.wait_for("mouse")
    assert (second["x"] - first["x"], second["y"] - first["y"]) == (9, 9)
    x, y = element(computer, "button")["at"]
    background(computer, {"type": "click", "x": x, "y": y})
    program.wait_for("count")


def test_found_elements_can_be_pressed(computer: Computer, program: Program) -> None:
    ref = element(computer, "button")["ref"]
    background(computer, {"type": "click", "ref": ref})
    program.wait_for("count")


def test_text_and_shortcuts_reach_the_field(
    computer: Computer, program: Program
) -> None:
    ref = element(computer, "text field")["ref"]
    background(computer, {"type": "type", "ref": ref, "text": "héllo 😀"})
    program.wait_for("text", lambda e: e["text"] == "héllo 😀")
    background(
        computer, {"type": "key", "keys": "ctrl+a"}, {"type": "type", "text": "x"}
    )
    program.wait_for("text", lambda e: e["text"] == "x")


def test_set_replaces_what_the_field_holds(
    computer: Computer, program: Program
) -> None:
    ref = element(computer, "text field")["ref"]
    background(computer, {"type": "set", "ref": ref, "text": "first"})
    background(computer, {"type": "set", "ref": ref, "text": "second"})
    program.wait_for("text", lambda e: e["text"] == "second")
    background(computer, {"type": "wait", "text": "second", "seconds": 5})


def test_a_control_can_be_named(computer: Computer, program: Program) -> None:
    background(computer, {"type": "click", "name": "count"})
    program.wait_for("count")


def in_form(computer: Computer, *actions: dict[str, Any]) -> dict[str, Any]:
    return computer(*actions, app="Windows PowerShell", window=FORM)


def test_a_form_hears_of_every_value(computer: Computer, form: Program) -> None:
    in_form(
        computer,
        {"type": "set", "name": "Notes", "text": "one\ntwo"},
        {"type": "set", "name": "Color", "text": "blue"},
    )
    assert form.wait_for("notes")["value"] == "one\r\ntwo"
    assert form.wait_for("color")["value"] == "Blue"
    with pytest.raises(AssertionError, match="something else"):
        in_form(computer, {"type": "set", "name": "Short", "text": "abcdef"})
    with pytest.raises(AssertionError, match="no such option"):
        in_form(computer, {"type": "set", "name": "Color", "text": "Mauve"})


@pytest.mark.parametrize("way", [("Start",), ("Tools", "Ask"), ("Help me",)])
def test_one_call_opens_a_dialog_and_fills_it_in(
    computer: Computer, form: Program, way: tuple[str, ...]
) -> None:
    computer(
        *({"type": "click", "name": name} for name in way),
        {"type": "set", "name": "Nickname", "text": "Bob"},
        {"type": "click", "name": "Confirm"},
        app="Windows PowerShell",
    )
    assert form.wait_for("closed")["value"] == "Bob"


def test_a_drop_down_tells_its_program(computer: Computer, program: Program) -> None:
    background(computer, {"type": "set", "name": "color", "text": "Blue"})
    assert program.wait_for("color")["index"] == 1


def test_a_field_with_several_lines_tells_its_program(
    computer: Computer, program: Program
) -> None:
    background(computer, {"type": "set", "name": "notes", "text": "one\ntwo"})
    assert program.wait_for("notes")["text"] == "one\r\ntwo"


def test_a_list_tells_its_program(computer: Computer, program: Program) -> None:
    background(computer, {"type": "click", "name": "Large"})
    assert program.wait_for("size")["index"] == 1


def test_a_menu_command_can_be_named(
    computer: Computer, program: Program, form: Program
) -> None:
    del form  # It is in front, so the menu is in the background.
    background(
        computer, {"type": "click", "name": "File"}, {"type": "click", "name": "Save"}
    )
    program.wait_for("saved")


def test_a_shortcut_runs_the_command_of_the_menu(
    computer: Computer, program: Program
) -> None:
    from pbi_agent.computer.windows.win32 import user32

    before = user32.GetForegroundWindow()
    background(computer, {"type": "key", "keys": "ctrl+s"})
    program.wait_for("saved")
    assert user32.GetForegroundWindow() == before


@pytest.mark.parametrize(
    ("name", "event"),
    [("Fruit 2", "fruit"), ("Fruit 30", "fruit"), ("Second", "page")],
)
def test_a_form_hears_what_is_selected(
    computer: Computer, form: Program, name: str, event: str
) -> None:
    in_form(computer, {"type": "click", "name": name})
    assert form.wait_for(event)["value"] == name


def test_a_dialog_can_be_larger_than_its_window(
    computer: Computer, form: Program
) -> None:
    in_form(
        computer,
        {"type": "click", "name": "Large"},
        {"type": "type", "name": "Last", "text": "x"},
    )
    assert form.wait_for("last")["value"] == "x"


def test_a_file_dialog_takes_a_name(computer: Computer, form: Program) -> None:
    in_form(computer, {"type": "click", "name": "Pick"}, {"type": "wait", "seconds": 1})
    shown = in_form(computer, {"type": "find"})["elements"]
    labels = ("File name", "Nom du fichier")
    names = [e["name"] for e in shown if e["name"].startswith(labels)]
    if not names:
        pytest.skip("Windows uses another language")
    open_it = "Open" if names[0].startswith("File") else "Ouvrir"
    in_form(
        computer,
        {"type": "set", "name": names[0], "text": "new.txt"},
        {"type": "click", "name": open_it},
    )
    assert form.wait_for("picked")["value"] == "new.txt"


def test_scrolling_down_turns_the_wheel_towards_the_user(
    computer: Computer, program: Program
) -> None:
    background(computer, {"type": "scroll", "x": 300, "y": 250, "amount": 200})
    turns = [program.wait_for("wheel")["turn"] for _ in range(2)]
    assert turns == [-120, -120]


def test_full_screen_clicks_hit_the_exact_pixel(
    computer: Computer, program: Program
) -> None:
    from pbi_agent.computer.windows import win32

    win32.user32.SetThreadDpiAwarenessContext(-4)
    shown = computer({"type": "open_app", "text": "python"})["images"][-1]
    if shown["width"] != win32.user32.GetSystemMetrics(0):
        pytest.skip("the display is too large for a full-size screenshot")
    point = win32.POINT(300, 250)
    win32.user32.ScreenToClient(program.window, ctypes.byref(point))
    place = {"x": 300 - point.x + 321, "y": 250 - point.y + 211}
    computer({"type": "click", **place})
    assert program.wait_for("mouse") == {"event": "mouse", "x": 321, "y": 211}


def test_the_users_esc_stops_full_screen_control(computer: Computer) -> None:
    from pbi_agent.computer.windows import win32

    computer({"type": "screenshot"})
    for flags in (0, 2):
        event = win32.Input(type=1)
        event.u.ki = win32.KeyboardInput(0x1B, 1, flags, 0, 0)
        win32.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))
    deadline = time.monotonic() + 5
    while not computer.stops and time.monotonic() < deadline:
        time.sleep(0.02)
    assert len(computer.stops) == 1
