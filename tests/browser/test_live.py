"""End-to-end checks in a real, headless Chrome with a scratch profile.

The fake Chrome cannot tell whether clicks land or videos play. Run these after
changing browser code: ``PBI_AGENT_TEST_CHROME=/path/to/chrome uv run pytest
tests/browser/test_live.py``.
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from pbi_agent.browser.browser import Browser
from pbi_agent.browser.discovery import CDP_URL_ENV
from pbi_agent.browser.recording import PLAYER_NAME, find_recording
from pbi_agent.tools import browser_use
from pbi_agent.tools.browser_use import render_browser_output
from pbi_agent.tools.types import ToolContext, ToolOutput

CHROME = os.environ.get("PBI_AGENT_TEST_CHROME", "")
# Taken before the tests get a private home: on Windows, Chrome refuses remote
# debugging when USERPROFILE is not the user's own.
_ENVIRONMENT = dict(os.environ)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not CHROME, reason="PBI_AGENT_TEST_CHROME is not set"),
]

_PAGE = """<!doctype html><title>Order</title><style>body {{ margin: 0 }}</style>
<form onsubmit="event.preventDefault(); out.textContent =
  JSON.stringify(Object.fromEntries(new FormData(this)))">
<label>Email <input name=email value="old text"></label>
<label>Size <select name=size><option>S</option><option>L</option></select></label>
<label>Day <input name=day type=date></label>
<label>Note <textarea name=note></textarea></label><button>Send</button></form>
<pre id=out></pre><div style="height: 3000px"></div>
<div id=host></div><script>host.attachShadow({{ mode: 'closed' }}).innerHTML =
  '<button onclick="document.title = `shadow`">In shadow</button>'</script>
<button onclick="if (confirm('Sure?')) document.title = 'confirmed'">Ask</button>
<input type=file id=picker style="display: none"
  onchange="document.title = this.files[0].name">
<button onclick="picker.click()">Attach</button>
<iframe title=Pay src="http://localhost:{port}/frame" style="padding: 9px"></iframe>
"""
_FRAME = """<!doctype html><button onclick="this.textContent = 'Paid'">Pay</button>
<input aria-label=Card>"""

# One list the browser drags, one that follows the pointer, and a frame.
_DRAG_PAGE = """<!doctype html><title>Board</title><style>
body {{ margin: 0 }} .far {{ height: 500px }} section {{ height: 80px; width: 200px }}
</style><div class=far></div>
<div role=button id=card draggable=true tabindex=0>Card</div>
<section role=group aria-label=Done tabindex=0 id=done>Done</section>
<div role=slider id=knob aria-label=Knob tabindex=0
  style="position: absolute; left: 300px; top: 20px; width: 40px; height: 40px"></div>
<iframe title=Frame src="http://localhost:{port}/dragframe"
  style="position: absolute; left: 500px; top: 100px"></iframe>
<script>
const log = [];
for (const type of ['dragstart', 'dragenter', 'drop', 'dragend', 'click', 'mouseup'])
  document.addEventListener(type, (e) => log.push(type + ':' + e.target.id));
card.addEventListener('dragstart', (e) => e.dataTransfer.setData('text/plain', 'card'));
done.addEventListener('dragover', (e) => e.preventDefault());
done.addEventListener('drop', (e) => {{
  e.preventDefault(); done.append(e.dataTransfer.getData('text/plain')); }});
knob.addEventListener('pointerdown', (e) => {{
  knob.setPointerCapture(e.pointerId);
  knob.onpointermove = (m) => {{
    if (m.buttons === 1) knob.style.left = m.clientX - 20 + 'px'; }};
  knob.onpointerup = () => {{ knob.onpointermove = null; }}; }});
</script>"""
_DRAG_FRAME = """<!doctype html><div role=button tabindex=0 draggable=true id=a>Inner</div>
<div role=button tabindex=0 id=b style="margin-top: 40px">Bin</div><script>
b.ondragover = (e) => e.preventDefault();
b.ondrop = () => { b.textContent = 'Dropped'; };
</script>"""


_NARROW = '{"width": 500, "height": 300, "deviceScaleFactor": 1, "mobile": false}'


class _Pages(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        port = self.server.server_address[1]
        pages = {
            "/frame": _FRAME,
            "/drag": _DRAG_PAGE.format(port=port),
            "/dragframe": _DRAG_FRAME,
        }
        body = pages.get(self.path, _PAGE.format(port=port)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        self.server.posts.append(self.path)  # type: ignore[attr-defined]
        self.do_GET()

    def log_message(self, format: str, *args: object) -> None:
        pass


class Live:
    def __init__(self, workspace: Path, url: str, posts: list[str]) -> None:
        self.workspace = workspace
        self.url = url
        self.posts = posts

    def error(self, action: str, **arguments: object) -> str:
        context = ToolContext(workspace_root=self.workspace, session_id="live")
        output = browser_use.handle({"action": action, **arguments}, context)
        assert output.is_error, output.result
        return output.result["error"]

    def use(self, action: str, **arguments: object) -> ToolOutput:
        context = ToolContext(workspace_root=self.workspace, session_id="live")
        output = browser_use.handle({"action": action, **arguments}, context)
        assert not output.is_error, output.result
        return output

    def text(self, action: str, **arguments: object) -> str:
        return render_browser_output(self.use(action, **arguments).result)

    def ref(self, query: str) -> int:
        line = self.text("snapshot", query=query).splitlines()[0]
        return int(line[1 : line.index("]")])


@pytest.fixture
def live(
    browser: Browser, workspace: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Live]:
    profile = tmp_path / "profile"
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Pages)
    posts: list[str] = []
    server.posts = posts  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    process = subprocess.Popen(
        [
            CHROME,
            "--headless=new",
            "--remote-debugging-port=0",
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--use-mock-keychain",
            # Retina pixels must not shift clicks or screenshots.
            "--force-device-scale-factor=2",
            "about:blank",
        ],
        env=_ENVIRONMENT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        port_file = profile / "DevToolsActivePort"
        deadline = time.monotonic() + 20
        while not (port_file.is_file() and "\n" in port_file.read_text()):
            assert time.monotonic() < deadline, "Chrome did not start"
            time.sleep(0.05)
        port = port_file.read_text().splitlines()[0]
        monkeypatch.setenv(CDP_URL_ENV, f"http://127.0.0.1:{port}")
        yield Live(workspace, f"http://127.0.0.1:{server.server_address[1]}/", posts)
    finally:
        browser.close()
        process.terminate()
        process.wait(10)
        server.shutdown()


def test_forms_frames_shadow_dom_and_dialogs(live: Live) -> None:
    live.use("open", url=live.url)
    live.use("type", ref=live.ref("textbox: Email"), text="a+B@c.eu")
    live.use("type", ref=live.ref("combobox: Size"), text="l")
    live.use("type", ref=live.ref("date: Day"), text="2026-12-24")
    live.use("type", ref=live.ref("textbox: Note"), text="é 你\n😀")
    live.use("click", ref=live.ref("button: Send"))
    assert live.text("js", code="JSON.parse(out.textContent)") == (
        '{"email":"a+B@c.eu","size":"L","day":"2026-12-24","note":"é 你\\n😀"}'
    )

    live.use("click", ref=live.ref("in shadow"))
    assert live.text("js", code="document.title") == "shadow"

    # The frame is another site, in another process.
    live.use("click", ref=live.ref("button: Pay"))
    live.use("type", ref=live.ref("Card"), text="4242")
    outline = live.text("snapshot")
    assert "button: Paid" in outline
    assert "textbox: Card = 4242" in outline

    assert "Sure?" in live.text("click", ref=live.ref("button: Ask"))
    live.use("dialog", accept=True)
    assert live.text("js", code="document.title") == "confirmed"


def test_drags_reach_pages_however_they_listen(live: Live) -> None:
    live.use("open", url=f"{live.url}drag")
    knob, done = live.ref("slider: Knob"), live.ref("group: Done")
    live.use("drag", ref=knob, to_x=160, to_y=40)
    live.use("drag", ref=live.ref("button: Card"), to_ref=done)
    assert "drop:done dragend:card" in live.text("js", code="log.join(' ')")
    assert live.text("js", code="[knob.style.left, done.textContent]") == (
        '["140px","Donecard"]'
    )
    live.use("drag", ref=live.ref("button: Inner"), to_ref=live.ref("button: Bin"))
    assert "button: Dropped" in live.text("snapshot")
    # The tab works on as before.
    live.use("js", code="log.length = 0")
    live.use("click", ref=live.ref("button: Card"))
    assert live.text("js", code="log.join(' ')") == "mouseup:card click:card"


def test_failing_scripts_run_once(live: Live) -> None:
    live.use("open", url=live.url)
    post = "fetch('/order', {method: 'POST'})"
    # The reply is HTML, so parsing it throws a SyntaxError.
    for code, target in (
        (f"const reply = await {post}; await reply.json()", {}),
        (f"{post}; JSON.parse('<')", {}),
        (f"{post}.then((reply) => reply.json())", {"selector": "#out"}),
    ):
        live.posts.clear()
        assert "SyntaxError" in live.error("js", code=code, **target)
        live.use("js", code="new Promise((done) => setTimeout(done, 200))")
        assert live.posts == ["/order"], code

    assert live.text("js", code="return 1 + 1") == "2"
    assert live.text("js", code="const a = 2; return el.id + a", selector="#out") == (
        "out2"
    )
    assert "SyntaxError" in live.error("js", code="1 +")


def test_keys_type_what_a_us_keyboard_would(live: Live) -> None:
    live.use("open", url=live.url)
    live.use("type", selector="[name=email]", text="a")
    for key in ("End", " ", "Shift+1", "Shift+/"):
        live.use("press", key=key)
    email = "document.querySelector('[name=email]').value"
    assert live.text("js", code=email) == "a !?"


def test_rejected_values_are_not_repeated(live: Live) -> None:
    live.use("open", url=live.url)
    for name in ("size", "day"):
        error = live.error("type", selector=f"[name={name}]", text="hunter2")
        assert "Cannot type into" in error
        assert "hunter2" not in error


def test_files_reach_hidden_inputs_without_a_system_dialog(live: Live) -> None:
    (live.workspace / "photo.png").write_bytes(b"x")
    live.use("open", url=live.url)

    asked = live.text("click", ref=live.ref("button: Attach"))
    assert "The page asks for a file" in asked
    ref = int(asked.partition("with ref ")[2].partition(".")[0])
    live.use("upload", ref=ref, paths=["photo.png"])
    assert live.text("js", code="document.title") == "photo.png"

    live.use("js", code="document.title = ''")
    live.use("upload", selector="#picker", paths=["photo.png"])
    assert live.text("js", code="picker.files.length") == "1"


def test_screenshot_coordinates_hit_what_they_show(live: Live) -> None:
    live.use("open", url=live.url)
    [image] = live.use("screenshot").attachments
    assert image.mime_type == "image/jpeg"
    box = "document.querySelector('button').getBoundingClientRect()"
    x, y = (
        float(live.text("js", code=f"{box}.{edge} + 5")) for edge in ("left", "top")
    )

    live.use("click", x=x, y=y)

    assert "old text" in live.text("js", code="out.textContent")


def test_recordings_export_a_playable_video(live: Live) -> None:
    live.use("record", op="start", title="Order demo")
    live.use("open", url=live.url)
    live.use("type", ref=live.ref("textbox: Email"), text="demo@shop.test")
    live.use("click", ref=live.ref("button: Send"))
    info = find_recording(live.use("record", op="stop").result["recording"]["id"])

    # In a narrow window the steps are below the replay, which must stay in view.
    live.use("open", url=(info.path / PLAYER_NAME).as_uri())
    live.use("cdp", method="Emulation.setDeviceMetricsOverride", params=_NARROW)
    live.use("wait", selector="#steps button")
    last = "document.querySelector('#steps li:last-child button').ariaCurrent"
    live.use("js", code="show(duration)")
    assert live.text("js", code=f"[scrollY, {last}]") == '[0,"true"]'

    live.use("record", op="export", path="demo.mp4")

    # Chrome plays it back itself: right size, and a seek lands on a real frame.
    video = (live.workspace / "demo.mp4").as_uri()
    live.use("open", url=video)
    facts = live.text(
        "js",
        code="""
          const video = document.querySelector('video');
          video.currentTime = 4;
          await new Promise((done) => video.addEventListener('seeked', done));
          return [video.videoWidth, video.videoHeight, video.duration > 5, !video.error];
        """,
    )
    assert facts == "[1920,1080,true,true]"
