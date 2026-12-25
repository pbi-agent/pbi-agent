from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from pbi_agent.browser import browser as browser_module
from pbi_agent.browser import page_session, scripts
from pbi_agent.browser import tab as tab_module
from pbi_agent.browser.browser import Browser
from pbi_agent.tools import browser_use
from pbi_agent.tools.browser_use import SPEC, render_browser_output
from pbi_agent.tools.types import ToolContext, ToolOutput
from tests.browser.conftest import UseBrowser
from tests.browser.fake_chrome import JPEG, FakeChrome, NoReply, ax_nodes

SHOP = "https://shop.test/"


@pytest.fixture
def shop(chrome: FakeChrome) -> FakeChrome:
    """A page with a field (ref 1) and a button (ref 2)."""
    chrome.titles[SHOP] = "Shop"
    chrome.nodes = ax_nodes(
        ("RootWebArea", "Shop", ("textbox", "Email"), ("button", "Buy"))
    )
    chrome.boxes = {2: (100, 40, 200, 20), 3: (100, 100, 80, 30)}
    return chrome


def _text(output: ToolOutput) -> str:
    return render_browser_output(output.result)


def _clicks(chrome: FakeChrome) -> list[tuple[Any, ...]]:
    return [
        (event["type"], event["x"], event["y"], event["button"], event["clickCount"])
        for event in chrome.sent("Input.dispatchMouseEvent")
        if event["type"] != "mouseMoved"
    ]


def test_open_read_and_click_by_ref(use: UseBrowser, shop: FakeChrome) -> None:
    opened = use("open", url="shop.test/")
    assert _text(opened) == f"Open shop.test\nt1 {SHOP} — Shop"
    # The user keeps looking at their own tab.
    assert shop.sent("Target.createTarget") == [
        {"url": "about:blank", "background": True}
    ]

    assert _text(use("snapshot")) == "[1] textbox: Email\n[2] button: Buy"

    assert _text(use("click", ref=2)) == 'Click "Buy"'
    assert _clicks(shop) == [
        ("mousePressed", 140, 115, "left", 1),
        ("mouseReleased", 140, 115, "left", 1),
    ]


def test_double_click_counts_up(use: UseBrowser, shop: FakeChrome) -> None:
    use("open", url=SHOP)
    use("snapshot")

    assert use("click", ref=2, count=2).result["summary"] == 'Double-click "Buy"'

    assert [event[-1] for event in _clicks(shop)] == [1, 1, 2, 2]


def test_refs_from_the_previous_page_are_refused(
    use: UseBrowser, shop: FakeChrome
) -> None:
    use("open", url=SHOP)
    use("snapshot")
    use("goto", url="https://other.test/")

    output = use("click", ref=2)

    assert output.is_error
    assert "take a new snapshot" in _text(output)
    assert _clicks(shop) == []


def test_covered_elements_are_not_clicked(use: UseBrowser, shop: FakeChrome) -> None:
    use("open", url=SHOP)
    use("snapshot")
    shop.click_problem = "is covered by <div.banner>"

    output = use("click", ref=2)

    assert output.is_error
    assert _text(output) == 'error: "Buy" is covered by <div.banner>.'
    assert _clicks(shop) == []


def test_elements_without_an_area_are_activated_by_script(
    use: UseBrowser, shop: FakeChrome
) -> None:
    use("open", url=SHOP)
    use("snapshot")
    shop.boxes[3] = (100, 100, 1, 1)

    assert not use("click", ref=2).is_error

    assert _clicks(shop) == []
    functions = [
        call["functionDeclaration"] for call in shop.sent("Runtime.callFunctionOn")
    ]
    assert scripts.ACTIVATE in functions


def test_screenshot_pixels_map_back_to_the_page(
    use: UseBrowser, chrome: FakeChrome
) -> None:
    # A wide window is scaled down to 1568 px; Retina and zoom must not matter.
    chrome.pixel_ratio, chrome.zoom = 3.0, 1.5
    chrome.replies["Page.getLayoutMetrics"] = {
        "cssVisualViewport": {
            "pageX": 0,
            "pageY": 0,
            "clientWidth": 3136,
            "clientHeight": 1000,
            "zoom": 1.5,
        }
    }
    use("open", url=SHOP)

    shot = use("screenshot")
    use("click", x=784, y=100)

    assert [image.mime_type for image in shot.attachments] == ["image/jpeg"]
    clip = chrome.sent("Page.captureScreenshot")[0]["clip"]
    assert clip["width"] == 3136 * 1.5
    assert clip["scale"] == pytest.approx(0.5 / 3.0)
    assert _clicks(chrome)[0][:3] == ("mousePressed", 1568, 200)


def test_typing_replaces_the_field_and_never_echoes_the_text(
    use: UseBrowser, shop: FakeChrome
) -> None:
    use("open", url=SHOP)
    use("snapshot")
    shop.field_value = "a@b"

    output = use("type", ref=1, text="a@b", submit=True)

    assert _text(output) == 'Type in "Email"'
    assert "a@b" not in json.dumps(output.result)
    pressed = [
        event.get("text")
        for event in shop.sent("Input.dispatchKeyEvent")
        if event["type"] == "keyDown"
    ]
    assert pressed == ["a", "@", "b", "\r"]


def test_typing_reports_what_the_field_kept(use: UseBrowser, shop: FakeChrome) -> None:
    use("open", url=SHOP)
    use("snapshot")
    shop.field_value = "123"

    output = use("type", ref=1, text="12345")

    assert output.result["notes"] == ['The field now contains "123".']


def test_line_breaks_are_inserted_instead_of_pressing_enter(
    use: UseBrowser, shop: FakeChrome
) -> None:
    use("open", url=SHOP)

    use("type", text="one\r\ntwo")

    assert shop.sent("Input.insertText") == [{"text": "one\ntwo"}]
    assert shop.sent("Input.dispatchKeyEvent") == []


def test_fields_that_refuse_text_say_why(use: UseBrowser, shop: FakeChrome) -> None:
    use("open", url=SHOP)
    use("snapshot")
    shop.field_outcome = "it is disabled"

    output = use("type", ref=1, text="x")

    assert _text(output) == 'error: Cannot type into "Email": it is disabled.'


def test_dialogs_opened_by_an_action_are_reported_then_answered(
    use: UseBrowser, shop: FakeChrome
) -> None:
    use("open", url=SHOP)
    use("snapshot")
    session_id = "session-target-1"

    def open_dialog(params: dict[str, Any]) -> dict[str, Any]:
        if params["type"] == "mouseReleased":
            dialog = {"type": "confirm", "message": "Buy now?"}
            shop.emit("Page.javascriptDialogOpening", dialog, session_id)
            raise NoReply
        return {}

    def answer(_params: dict[str, Any]) -> dict[str, Any]:
        shop.emit("Page.javascriptDialogClosed", {}, session_id)
        return {}

    shop.replies["Input.dispatchMouseEvent"] = open_dialog
    shop.replies["Page.handleJavaScriptDialog"] = answer

    clicked = use("click", ref=2)
    assert not clicked.is_error
    assert 'dialog (confirm): "Buy now?"' in _text(clicked)
    blocked = use("snapshot")
    assert blocked.is_error
    assert "Buy now?" in _text(blocked)

    assert not use("dialog", accept=False).is_error
    assert shop.sent("Page.handleJavaScriptDialog") == [{"accept": False}]
    assert not use("snapshot").is_error


def test_each_agent_has_its_own_tab(use: UseBrowser, shop: FakeChrome) -> None:
    shop.add_tab("mine", "https://mail.test/", "Inbox")
    use("open", url=SHOP)
    use("open", url="https://other.test/", session="second")

    assert _text(use("tabs")).splitlines() == [
        "t1 Inbox — https://mail.test/",
        "t2* Shop — https://shop.test/",
        "t3 https://other.test/ (in use by another agent)",
    ]
    # Reading in one chat stays in its own tab.
    assert use("snapshot").result["tab"] == "t2"
    assert use("snapshot", session="second").result["tab"] == "t3"


def test_the_users_tab_is_used_only_when_named(
    use: UseBrowser, chrome: FakeChrome
) -> None:
    chrome.add_tab("mine", "https://mail.test/", "Inbox")

    refused = use("snapshot")
    assert _text(refused) == (
        "error: No tab yet. Use open, or pass a tab ID from tabs."
    )

    assert use("snapshot", tab="t1").result["title"] == "Inbox"
    assert use("snapshot").result["tab"] == "t1"
    assert _text(use("snapshot", tab="t9")).startswith("error: No tab t9.")


def test_open_never_takes_over_a_named_tab(use: UseBrowser, chrome: FakeChrome) -> None:
    chrome.add_tab("mine", "https://mail.test/", "Inbox")

    assert use("open", url=SHOP, tab="t1").result["tab"] == "t2"

    assert chrome.targets["mine"]["url"] == "https://mail.test/"


def test_incognito_and_other_profiles_stay_private(
    use: UseBrowser, chrome: FakeChrome
) -> None:
    chrome.add_tab("mine", "https://mail.test/", "Inbox")
    chrome.add_tab("private", "https://secret.test/", "Secret", profile_id="incognito")

    assert _text(use("tabs")) == "t1 Inbox — https://mail.test/"
    assert _text(use("snapshot", tab="t2")).startswith("error: No tab t2.")


def test_sleeping_tabs_fail_fast_and_wake_by_reloading(
    use: UseBrowser, chrome: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browser_module, "_ATTACH_TIMEOUT_SECONDS", 0.2)
    chrome.add_tab("asleep", "https://mail.test/", "Inbox")
    chrome.freeze("Page.enable")

    # The second try must not wait for the full command timeout either.
    for _ in range(2):
        output = use("snapshot", tab="t1")
        assert output.is_error
        assert "goto with url reload wakes it" in _text(output)

    assert not use("goto", url="reload").is_error
    assert chrome.sent("Page.reload") == [{}]


def test_pages_that_never_finish_loading_cost_one_wait(
    use: UseBrowser, shop: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tab_module, "LOAD_TIMEOUT_SECONDS", 0.5)
    use("open", url=SHOP)
    use("snapshot")
    shop.emit("Page.frameStartedLoading", {"frameId": "target-1"}, "session-target-1")

    first = use("click", ref=2)
    started = time.monotonic()
    second = use("click", ref=2)

    assert first.result["notes"] == ["The page is still loading."]
    assert second.result["notes"] == ["The page is still loading."]
    assert time.monotonic() - started < 0.45


def test_pages_that_keep_redirecting_cost_one_wait(
    use: UseBrowser, shop: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(page_session, "LOAD_TIMEOUT_SECONDS", 0.3)
    monkeypatch.setattr(page_session, "_CONTENT_TIMEOUT_SECONDS", 0.1)
    use("open", url=SHOP)
    use("snapshot")
    stop = threading.Event()

    def redirect() -> None:
        # Each new load restarts the tab's own limit.
        while not stop.wait(0.02):
            shop.emit(
                "Page.frameStartedLoading",
                {"frameId": "target-1"},
                "session-target-1",
            )

    loop = threading.Thread(target=redirect)
    loop.start()
    # Without a limit this call would not return until the redirects end.
    guard = threading.Timer(5, stop.set)
    guard.start()
    try:
        output = use("click", ref=2)
        assert not stop.is_set()
    finally:
        guard.cancel()
        stop.set()
        loop.join()

    assert output.result["notes"] == ["The page is still loading."]


def test_elements_parked_off_screen_are_activated_by_script(
    use: UseBrowser, shop: FakeChrome
) -> None:
    use("open", url=SHOP)
    use("snapshot")
    shop.boxes[3] = (-9999, 100, 80, 30)

    assert not use("click", ref=2).is_error

    assert _clicks(shop) == []


def test_a_page_replaced_while_reading_leaves_no_refs(
    use: UseBrowser, shop: FakeChrome, browser: Browser
) -> None:
    use("open", url=SHOP)

    def navigate_meanwhile(_params: dict[str, Any]) -> dict[str, Any]:
        frame = {"id": "target-1", "url": "https://other.test/"}
        shop.emit("Page.frameNavigated", {"frame": frame}, "session-target-1")
        return {"nodes": shop.nodes}

    shop.replies["Accessibility.getFullAXTree"] = navigate_meanwhile

    assert "changed while it was read" in _text(use("snapshot"))
    assert "Unknown ref 1" in _text(use("click", ref=1))


def test_closing_a_tab_leaves_none(use: UseBrowser, shop: FakeChrome) -> None:
    use("open", url=SHOP)

    assert _text(use("close")) == "Close tab Shop"
    assert "No tab yet" in _text(use("snapshot"))


def test_popups_and_downloads_are_reported(use: UseBrowser, shop: FakeChrome) -> None:
    use("open", url=SHOP)
    use("snapshot")

    def react(params: dict[str, Any]) -> dict[str, Any]:
        if params["type"] == "mouseReleased":
            popup = {"targetId": "popup", "type": "page", "url": "https://pay.test/"}
            shop.targets["popup"] = {**popup, "title": "Pay"}
            info = {**popup, "title": "Pay", "openerId": "target-1"}
            shop.emit("Target.targetCreated", {"targetInfo": info})
            shop.emit(
                "Page.downloadWillBegin",
                {"suggestedFilename": "invoice.pdf"},
                "session-target-1",
            )
        return {}

    shop.replies["Input.dispatchMouseEvent"] = react

    assert use("click", ref=2).result["notes"] == [
        "Opened new tab t2: https://pay.test/",
        "Download started: invoice.pdf",
    ]


def test_scripts_accept_expressions_and_statements(
    use: UseBrowser, shop: FakeChrome, workspace: Path
) -> None:
    def evaluate(params: dict[str, Any]) -> dict[str, Any]:
        if params["expression"] in {
            "return 5",
            scripts.parse_only("return 5", in_element=False),
        }:
            error = {"className": "SyntaxError", "description": "Illegal return"}
            return {"result": {}, "exceptionDetails": {"exception": error}}
        return {"result": {"type": "string", "value": "héllo"}}

    use("open", url=SHOP)
    shop.replies["Runtime.evaluate"] = evaluate

    assert _text(use("js", code="return 5")) == "héllo"

    saved = use("js", code="document.title", path="out/title.txt")
    assert _text(saved) == "Saved out/title.txt (1 KB)"
    assert (workspace / "out" / "title.txt").read_text(encoding="utf-8") == "héllo"


@pytest.mark.parametrize("ref", [None, 1])
def test_scripts_that_throw_a_syntax_error_run_once(
    use: UseBrowser, shop: FakeChrome, ref: int | None
) -> None:
    code = "send() || JSON.parse('<')"
    error = {"className": "SyntaxError", "description": "SyntaxError: Unexpected '<'"}
    failure = {"result": {}, "exceptionDetails": {"exception": error}}
    method = "Runtime.callFunctionOn" if ref else "Runtime.evaluate"
    source = "functionDeclaration" if ref else "expression"
    parse_only = scripts.parse_only(code, in_element=ref is not None)
    use("open", url=SHOP)
    use("snapshot")
    shop.replies["Runtime.evaluate"] = lambda params: (
        {"result": {}} if params["expression"] == parse_only else failure
    )
    shop.replies["Runtime.callFunctionOn"] = failure

    output = use("js", code=code, ref=ref)

    assert _text(output).startswith("error: JavaScript error: SyntaxError")
    runs = [params[source] for params in shop.sent(method)]
    assert len([run for run in runs if code in run and run != parse_only]) == 1


def test_raw_commands_reach_the_tab_or_the_browser(
    use: UseBrowser, shop: FakeChrome, workspace: Path
) -> None:
    use("open", url=SHOP)
    use("snapshot")
    shop.replies["Browser.getVersion"] = {"product": "Chrome/1"}
    shop.replies["Page.printToPDF"] = {"data": "JVBERi0="}

    assert _text(use("cdp", method="Browser.getVersion")) == '{"product":"Chrome/1"}'
    use("cdp", method="DOM.focus", params='{"extra": 1}', ref=2)
    use("cdp", method="Page.printToPDF", path="page.pdf")

    commands = {command.method: command for command in shop.commands}
    assert commands["Browser.getVersion"].session_id is None
    assert commands["DOM.focus"].session_id == "session-target-1"
    assert commands["DOM.focus"].params == {"extra": 1, "backendNodeId": 3}
    assert (workspace / "page.pdf").read_bytes() == b"%PDF-"
    assert "not valid JSON" in _text(use("cdp", method="DOM.focus", params="{"))


def test_events_show_problems_once(use: UseBrowser, shop: FakeChrome) -> None:
    use("open", url=SHOP)
    session_id = "session-target-1"
    request = {"method": "GET", "url": "https://shop.test/api"}
    shop.emit(
        "Network.requestWillBeSent", {"requestId": "1", "request": request}, session_id
    )
    response = {"status": 500, "url": request["url"]}
    shop.emit(
        "Network.responseReceived", {"requestId": "1", "response": response}, session_id
    )

    def replay(_params: dict[str, Any]) -> dict[str, Any]:
        message = {"type": "error", "args": [{"value": "boom"}, {"value": 3}]}
        shop.emit("Runtime.consoleAPICalled", message, session_id)
        return {}

    shop.replies["Runtime.enable"] = replay

    assert _text(use("events")).splitlines() == [
        "HTTP 500: GET https://shop.test/api",
        "console.error: boom 3",
    ]
    assert _text(use("events")) == "No new events."


def test_events_never_turn_on_domains_that_freeze_the_page(
    use: UseBrowser, shop: FakeChrome
) -> None:
    use("open", url=SHOP)

    assert "need Fetch.enable through cdp" in _text(use("events", method="Fetch"))
    assert "Debugger.enable" in _text(use("events", method="Debugger.paused"))
    assert not shop.sent("Fetch.enable")
    assert not shop.sent("Debugger.enable")

    # The agent turned it on itself, so its events are there to read.
    shop.emit("Fetch.requestPaused", {"requestId": "1"}, "session-target-1")
    use("js", code="1")
    assert _text(use("events", method="Fetch")) == (
        'Fetch.requestPaused {"requestId":"1"}'
    )


def test_a_space_presses_the_space_bar(use: UseBrowser, shop: FakeChrome) -> None:
    use("open", url=SHOP)

    use("press", key=" ")

    assert [event["code"] for event in shop.sent("Input.dispatchKeyEvent")] == [
        "Space",
        "Space",
    ]
    assert _text(use("press", key="")) == 'error: Action "press" needs key.'


def test_screenshot_exports_stay_out_of_the_workspace(
    use: UseBrowser,
    shop: FakeChrome,
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: home)
    use("open", url=SHOP)
    root = home / ".pbi-agent" / "browser-screenshots"
    path = ".claude/worktrees/settings-tooltip/before.png"
    preview = use("screenshot")
    assert not preview.is_error and not root.exists()
    shot = use("screenshot", path=path)
    [first] = root.glob("*/before.png")
    assert f"Saved {first} (" in _text(shot)
    assert first.read_bytes() == JPEG + shop.screen

    shop.screen = b"updated"
    cdp = use("cdp", method="Page.captureScreenshot", path=path)
    [second] = set(root.glob("*/before.png")) - {first}
    assert f"Saved {second} (" in _text(cdp)
    assert second.read_bytes() == JPEG + shop.screen
    assert first.read_bytes() != second.read_bytes()
    assert not (workspace / path).exists()


def test_files_stay_inside_the_workspace(
    use: UseBrowser, shop: FakeChrome, workspace: Path
) -> None:
    (workspace / "photo.png").write_bytes(b"x")
    use("open", url=SHOP)
    use("snapshot")

    assert not use("upload", ref=1, paths=["photo.png"]).is_error
    [sent] = shop.sent("DOM.setFileInputFiles")
    assert sent["files"] == [str(workspace / "photo.png")]

    for call in (
        use("upload", ref=1, paths=["../secret.txt"]),
        use("js", code="1", path="/tmp/outside.txt"),
        use("screenshot", path="../shot.png"),
    ):
        assert call.is_error
        assert "outside the workspace" in _text(call)
    assert _text(use("upload", ref=1, paths=["nope.png"])).startswith("error: No file")


@pytest.mark.parametrize(
    ("url", "opened"),
    [
        ("example.com/a?b=1", "https://example.com/a?b=1"),
        ("localhost:3000", "http://localhost:3000"),
        ("192.168.1.4/admin", "http://192.168.1.4/admin"),
        ("http://plain.test", "http://plain.test"),
        ("about:blank", "about:blank"),
    ],
)
def test_addresses_are_completed_like_in_an_address_bar(
    use: UseBrowser, chrome: FakeChrome, url: str, opened: str
) -> None:
    use("open", url=url)
    assert chrome.sent("Page.navigate") == [{"url": opened}]


def test_failed_navigation_is_an_error(use: UseBrowser, chrome: FakeChrome) -> None:
    chrome.replies["Page.navigate"] = {"errorText": "net::ERR_NAME_NOT_RESOLVED"}

    output = use("open", url="nope.test")

    assert output.is_error
    assert "ERR_NAME_NOT_RESOLVED" in _text(output)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"action": "dance"}, "action: Input should be"),
        ({"action": "click", "colour": "red"}, "colour: Extra inputs"),
        ({"action": "click", "ref": "first"}, "ref: Input should be a valid integer"),
    ],
)
def test_invalid_arguments_are_explained_without_a_browser(
    arguments: dict[str, Any], message: str
) -> None:
    output = browser_use.handle(arguments, ToolContext())
    assert output.is_error
    assert message in _text(output)


def test_missing_targets_are_explained(use: UseBrowser, shop: FakeChrome) -> None:
    use("open", url=SHOP)
    assert "needs ref, selector or x and y" in _text(use("click"))
    assert 'Action "type" needs text' in _text(use("type"))
    # Some models send every parameter, with null for the unused ones.
    assert not use("snapshot", ref=None, query=None).is_error


def test_broken_unicode_from_pages_can_be_stored(
    use: UseBrowser, shop: FakeChrome
) -> None:
    shop.titles[SHOP] = "bad \ud83d title"
    output = use("open", url=SHOP)
    assert output.result["title"].encode("utf-8") == b"bad ? title"


def test_sub_agents_do_not_share_the_chats_tab(
    use: UseBrowser, shop: FakeChrome, browser: Browser, workspace: Path
) -> None:
    use("open", url=SHOP)
    child = ToolContext(workspace_root=workspace, session_id="chat", sub_agent_depth=1)

    output = browser_use.handle({"action": "snapshot"}, child)

    assert "No tab yet" in _text(output)


def test_schema_and_validation_accept_the_same_arguments() -> None:
    from pbi_agent.browser.arguments import Arguments

    assert set(SPEC.parameters_schema["properties"]) == set(Arguments.model_fields)
