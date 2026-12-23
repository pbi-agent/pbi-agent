"""Stopping, blocked apps and other things the agent must not get past."""

from __future__ import annotations

from html import unescape
from pathlib import Path
from typing import Any

import pytest

import pbi_agent
from pbi_agent.computer import DEFAULT_BLOCKED_APPS, OWN_TITLE
from pbi_agent.computer.driver import App, Rect, Window
from pbi_agent.computer.policy import is_own_window

from .fakes import MAIL, NOTE, SCREEN, Desk, FakeDriver, button

SHOT = {"type": "screenshot"}
VAULT = Window(7, App("1Password 8", 70), "Vault", Rect(0, 0, 500, 500))
BROWSER = App("Google Chrome", 80)
OWN = Window(8, BROWSER, f"{OWN_TITLE} - Google Chrome", Rect(0, 0, 500, 500))
STATIC = Path(pbi_agent.__file__).parent / "web" / "static" / "app"


def _desk(*windows: Window, **options: Any) -> Desk:
    options.setdefault("blocked_apps", DEFAULT_BLOCKED_APPS)
    return Desk(FakeDriver(*windows), **options)


def test_blocked_app_is_neither_shown_nor_controlled() -> None:
    desk = _desk(VAULT, NOTE)

    result = desk.run(SHOT, app="1Password 8")

    assert "blocked in Settings" in result["error"]
    assert "images" not in result
    assert desk.driver.captures == []


def test_blocked_app_is_not_opened() -> None:
    desk = _desk(NOTE)
    desk.driver.installed["1Password"] = VAULT

    background = desk.run(SHOT, app="1Password")
    full_screen = desk.run({"type": "open_app", "text": "1Password"})

    assert "blocked in Settings" in background["error"]
    assert "blocked in Settings" in full_screen["error"]
    assert desk.driver.inputs == []


def test_blocked_names_match_whole_words_only() -> None:
    passwords = Window(9, App("Passwordless", 90), "", Rect(0, 0, 99, 99))

    assert "error" not in _desk(passwords).run(SHOT, app="Passwordless")


def test_the_user_can_empty_the_blocked_list() -> None:
    assert "error" not in _desk(VAULT, blocked_apps=()).run(SHOT, app="1Password 8")


def test_own_window_is_blocked_but_the_browser_is_not() -> None:
    page = Window(9, BROWSER, "Docs - Google Chrome", Rect(0, 0, 500, 500))
    desk = _desk(OWN, page)

    own = desk.run(SHOT, app="Google Chrome")
    other = desk.run(SHOT, app="Google Chrome", window="Docs")

    assert "pbi-agent's own window" in own["error"]
    assert other["window"] == "Docs - Google Chrome"


@pytest.mark.parametrize(
    ("title", "own"),
    [
        (OWN_TITLE, True),
        (f"{OWN_TITLE} - Google Chrome", True),
        (f"{OWN_TITLE} et 3 pages de plus - Personnel - Microsoft Edge", True),
        (f"Work — {OWN_TITLE}", True),
        # A folder or project of the same name is not our page.
        ("pbi-agent", False),
        ("pbi-agent — engine.py", False),
    ],
)
def test_own_window_titles(title: str, own: bool) -> None:
    assert is_own_window(title) is own


def test_the_web_page_carries_the_title_that_is_blocked() -> None:
    page = (STATIC / "index.html").read_text(encoding="utf-8")

    assert f"<title>{OWN_TITLE}</title>" in unescape(page)


def test_a_part_of_a_blocked_app_is_blocked_too() -> None:
    extra = App("PasswordsMenuBarExtra", 91, parents=("Passwords",))
    desk = _desk(Window(9, extra, "", Rect(0, 0, 99, 99)))

    assert "blocked in" in desk.run(SHOT, app="PasswordsMenuBarExtra")["error"]


def test_a_window_that_becomes_blocked_stops_the_batch() -> None:
    page = Window(9, BROWSER, "Docs", Rect(0, 0, 500, 500))
    desk = _desk(page)
    desk.run(SHOT, app="Google Chrome")
    desk.driver.react = lambda action: desk.driver.replace(9, title=OWN_TITLE)

    result = desk.run(
        {"type": "key", "keys": "ctrl+tab"},
        {"type": "type", "text": "approve"},
        app="Google Chrome",
    )

    assert result["failed"] == {"index": 2, "type": "type"}
    assert [entry[0] for entry in desk.driver.inputs] == ["key"]
    assert result["images"] == []


def test_privacy_settings_are_blocked() -> None:
    settings = Window(5, App("System Settings", 50), "Sécurité", Rect(0, 0, 99, 99))
    desk = _desk(settings)
    allowed = desk.run(SHOT, app="System Settings")
    desk.driver.privacy_titles = {"Sécurité"}

    refused = desk.run(SHOT, app="System Settings")

    assert "error" not in allowed
    assert "blocked in Settings" in refused["error"]


@pytest.mark.parametrize(
    "action",
    [
        {"type": "click", "x": 10, "y": 10},
        {"type": "drag", "x": 1000, "y": 800, "to_x": 10, "to_y": 10},
        {"type": "scroll", "x": 10, "y": 10},
        {"type": "type", "text": "x"},
        {"type": "key", "keys": "enter"},
    ],
)
def test_full_screen_input_never_reaches_a_blocked_window(
    action: dict[str, Any],
) -> None:
    desk = _desk(VAULT, NOTE)
    desk.run(SHOT)

    result = desk.run(action)

    assert "blocked in Settings" in result["error"]
    assert desk.driver.inputs == []


def test_full_screen_find_never_reads_a_blocked_window() -> None:
    desk = _desk(VAULT, NOTE)
    desk.driver.elements = [button("Reveal password")]

    result = desk.run({"type": "find", "text": "reveal"})

    assert "blocked in Settings" in result["error"]
    assert (desk.driver.searched, result["elements"]) == ([], [])


def test_refs_never_reach_another_window_or_app() -> None:
    inbox = Window(3, MAIL, "Inbox", Rect(100, 50, 800, 600))
    desk = _desk(inbox, NOTE)
    desk.driver.elements = [button("Send", Rect(150, 100, 40, 20))]
    ref = desk.run({"type": "find"})["elements"][0]["ref"]

    elsewhere = desk.run({"type": "click", "ref": ref}, app="Notes")
    assert "in another window" in elsewhere["error"]

    # Mail went behind another app, so a click there would hit that one.
    desk.driver.stack.reverse()
    covered = desk.run({"type": "click", "ref": ref})
    typed = desk.run({"type": "type", "ref": ref, "text": "hi"})
    assert "Another app is in the way" in covered["error"]
    assert "Another app is in the way" in typed["error"]
    assert desk.driver.inputs == []


def test_refs_die_when_their_window_turns_into_a_blocked_page() -> None:
    page = Window(9, BROWSER, "Docs", Rect(0, 0, 500, 500))
    desk = _desk(page, NOTE)
    desk.driver.elements = [button("Allow", Rect(10, 10, 20, 20))]
    desk.run({"type": "find"}, app="Google Chrome")
    desk.driver.replace(9, title=OWN_TITLE)
    desk.driver.stack.reverse()

    result = desk.run({"type": "click", "ref": "e1"})

    assert "pbi-agent's own window" in result["error"]
    assert desk.driver.inputs == []


def test_no_picture_leaves_once_the_page_became_blocked() -> None:
    page = Window(9, BROWSER, "Docs", Rect(0, 0, 500, 500))
    desk = _desk(page)
    desk.driver.on_capture = lambda: desk.driver.replace(9, title=OWN_TITLE)

    looked = desk.run(SHOT, app="Google Chrome")
    desk.driver.replace(9, title="Docs")
    switched = desk.run({"type": "key", "keys": "ctrl+tab"}, app="Google Chrome")

    for result in (looked, switched):
        assert result["images"] == []
        assert "pbi-agent's own window" in result["notes"][0]


def test_long_text_stops_when_a_blocked_app_or_another_one_comes_up() -> None:
    for newcomer, reason in (
        (VAULT, "blocked in Settings"),
        (Window(3, MAIL, "Inbox", Rect(0, 0, 400, 300)), "Another app came to the"),
    ):
        desk = _desk(NOTE)
        stack = desk.driver.stack
        desk.driver.react = lambda _, new=newcomer, s=stack: s.insert(0, new)

        result = desk.run({"type": "type", "text": "secret " * 20})

        assert reason in result["error"]
        assert desk.driver.inputs == [("type", SCREEN.id, ("secret " * 20)[:25])]


def test_clicks_pass_through_panels_only_to_allowed_windows() -> None:
    desk = _desk(NOTE)
    desk.run(SHOT)
    overlay = Window(3, App("Screen ruler", 33), "", Rect(0, 0, 1600, 900))
    desk.driver.windows_at = lambda x, y: [overlay, VAULT]

    result = desk.run({"type": "click", "x": 10, "y": 10})

    assert "blocked in Settings" in result["error"]
    assert desk.driver.inputs == []


def test_full_screen_leaves_blocked_windows_out_of_the_picture() -> None:
    desk = _desk(OWN, VAULT, NOTE)

    result = desk.run(SHOT)

    assert result["images"]
    assert desk.driver.hidden == [OWN.id, VAULT.id]


def test_full_screen_can_be_turned_off() -> None:
    desk = _desk(NOTE, full_screen=False)

    refused = desk.run(SHOT)
    allowed = desk.run(SHOT, app="Notes")

    assert "turned off in Settings" in refused["error"]
    assert "error" not in allowed
    assert desk.driver.log[0] == ("begin", False)
    # Background control must not borrow the front either.
    assert desk.driver.may_take_focus is False


def test_does_nothing_behind_a_lock_screen() -> None:
    desk = _desk(NOTE)
    desk.driver.is_locked = True

    for target in ({}, {"app": "Notes"}):
        result = desk.run({"type": "type", "text": "secret"}, **target)
        assert "screen is locked" in result["error"]
        assert "images" not in result
    assert desk.driver.inputs == []


def test_stops_when_the_screen_locks_during_a_batch() -> None:
    desk = _desk(NOTE)
    desk.driver.react = lambda action: setattr(desk.driver, "is_locked", True)

    result = desk.run(
        {"type": "key", "keys": "a"}, {"type": "key", "keys": "b"}, app="Notes"
    )

    assert "screen is locked" in result["error"]
    assert len(desk.driver.inputs) == 1
    assert result["images"] == []


def test_stop_ends_the_batch_before_the_next_action() -> None:
    desk = _desk(NOTE)
    desk.options["stop"] = lambda: bool(desk.driver.inputs)

    result = desk.run(
        {"type": "key", "keys": "a"}, {"type": "key", "keys": "b"}, app="Notes"
    )

    assert result["stopped"] is True
    assert (result["done"], len(desk.driver.inputs)) == (1, 1)
    assert desk.driver.log[-1] == ("end",)


def test_stop_cuts_a_wait_short() -> None:
    desk = _desk(NOTE)
    desk.options["stop"] = lambda: desk.clock.now > 2

    result = desk.run({"type": "wait", "seconds": 30}, app="Notes")

    assert result["stopped"] is True
    assert desk.clock.now < 3


def test_input_is_released_when_an_action_crashes() -> None:
    desk = _desk(NOTE)

    def fail(action: str) -> None:
        raise RuntimeError(action)

    desk.driver.react = fail

    with pytest.raises(RuntimeError):
        desk.run({"type": "key", "keys": "a"}, app="Notes")
    assert desk.driver.log[-1] == ("end",)


def test_full_screen_uses_the_requested_display() -> None:
    desk = _desk(NOTE)

    assert desk.run(SHOT, display=1)["display"] == SCREEN.number
