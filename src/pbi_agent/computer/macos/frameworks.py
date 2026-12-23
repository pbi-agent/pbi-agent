"""PyObjC has no type stubs and is installed only on macOS, so it stays untyped."""

from __future__ import annotations

from importlib import import_module
from typing import Any

AppKit: Any = import_module("AppKit")
Foundation: Any = import_module("Foundation")
Quartz: Any = import_module("Quartz")
AX: Any = import_module("ApplicationServices")
ScreenCaptureKit: Any = import_module("ScreenCaptureKit")
