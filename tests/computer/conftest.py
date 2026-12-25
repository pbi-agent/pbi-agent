"""The Windows driver on a simulated desktop. It runs on every system."""

from __future__ import annotations

import ctypes
import sys
import time
from collections.abc import Iterator
from importlib import import_module
from types import SimpleNamespace
from typing import Any

import pytest

from pbi_agent.computer.actions import parse_request
from pbi_agent.computer.engine import Engine
from tests.computer.fake_windows import Automation, ComError, FakeWindows, Library

WINDOWS = "pbi_agent.computer.windows"


class Pc:
    def __init__(self, desktop: FakeWindows, automation: Automation) -> None:
        self.desktop = desktop
        self.automation = automation
        self.driver: Any = import_module(f"{WINDOWS}.driver").WindowsDriver()
        self.engine = Engine(self.driver, sleep=desktop.sleep, clock=desktop.clock)
        self.stopped: list[bool] = []

    def run(self, *actions: dict[str, Any], **options: Any) -> dict[str, Any]:
        targets = {"app", "window", "display"}
        arguments = {k: options.pop(k) for k in targets & options.keys()}
        request = parse_request({"actions": list(actions), **arguments})
        return self.engine.run(
            request,
            stop=lambda: bool(self.stopped),
            on_stop=lambda: self.stopped.append(True),
            **options,
        )


def _forget(name: str) -> None:
    for module in [m for m in sys.modules if m == name or m.startswith(f"{name}.")]:
        del sys.modules[module]


@pytest.fixture
def pc(monkeypatch: pytest.MonkeyPatch) -> Iterator[Pc]:
    desktop = FakeWindows()
    automation = Automation(desktop)
    patterns = (
        *("Invoke", "Toggle", "SelectionItem", "ExpandCollapse", "ScrollItem"),
        *("Value", "RangeValue", "ItemContainer", "VirtualizedItem"),
    )
    types = SimpleNamespace(
        CUIAutomation8="automation",
        IUIAutomation2="interface",
        **{f"IUIAutomation{name}Pattern": name for name in patterns},
    )
    client = SimpleNamespace(
        GetModule=lambda _library: types,
        CreateObject=lambda _kind, interface: automation,
    )
    monkeypatch.setattr(
        ctypes, "WinDLL", lambda _name, **_options: Library(desktop), raising=False
    )
    monkeypatch.setattr(ctypes, "HRESULT", ctypes.c_long, raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    monkeypatch.setitem(sys.modules, "comtypes", SimpleNamespace(COMError=ComError))
    monkeypatch.setitem(sys.modules, "comtypes.client", client)
    monkeypatch.setitem(sys.modules, "comtypes.gen.UIAutomationClient", types)
    monkeypatch.setattr(time, "sleep", desktop.sleep)
    monkeypatch.setattr(time, "monotonic", desktop.clock)
    _forget(WINDOWS)
    pc = Pc(desktop, automation)
    yield pc
    pc.driver.close()
    _forget(WINDOWS)
