"""What lets the user stop full-screen control: a banner and the Esc key."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from pbi_agent.computer.driver import Rect
from pbi_agent.computer.macos.frameworks import AppKit, Foundation, Quartz

ESCAPE_KEY_CODE = 53
_MODIFIERS = (
    Quartz.kCGEventFlagMaskCommand
    | Quartz.kCGEventFlagMaskControl
    | Quartz.kCGEventFlagMaskAlternate
)

OnMain = Callable[[Callable[[], Any]], Any]


class PbiAgentStopButton(Foundation.NSObject):
    """Forwards the button's click to Python."""

    callback: Callable[[], None] = staticmethod(lambda: None)

    def pressed_(self, sender: Any) -> None:
        del sender
        self.callback()


class StopControls:
    """Shown from the first full-screen batch until the turn ends."""

    def __init__(self, on_main: OnMain) -> None:
        self._on_main = on_main
        self._panel: Any = None
        self._target: Any = None
        self._tap: Any = None
        self._loop: Any = None

    @property
    def window_id(self) -> int | None:
        return self._on_main(self._panel.windowNumber) if self._panel else None

    def show(self, on_stop: Callable[[], None]) -> None:
        if self._panel is not None:
            return
        self._on_main(lambda: self._open_panel(on_stop))
        ready = threading.Event()
        threading.Thread(
            target=self._watch_escape, args=(on_stop, ready), daemon=True
        ).start()
        ready.wait(2)

    def hide(self) -> None:
        panel, self._panel = self._panel, None
        if panel is None:
            return
        self._on_main(lambda: panel.orderOut_(None))
        if self._tap is not None:
            Quartz.CGEventTapEnable(self._tap, False)
            Quartz.CFRunLoopStop(self._loop)
            self._tap = self._loop = None

    @contextmanager
    def clear_of(self, *points: tuple[float, float]) -> Iterator[None]:
        """Keep the agent's own clicks from landing on the Stop button."""
        panel = self._panel
        if panel is None or not any(
            self._on_main(self._frame).contains(*point) for point in points
        ):
            yield
            return
        self._on_main(lambda: panel.orderOut_(None))
        try:
            yield
        finally:
            self._on_main(lambda: panel.orderFrontRegardless())

    def _frame(self) -> Rect:
        frame = self._panel.frame()
        height = AppKit.NSScreen.screens()[0].frame().size.height
        top = height - frame.origin.y - frame.size.height
        return Rect(frame.origin.x, top, frame.size.width, frame.size.height)

    def _open_panel(self, on_stop: Callable[[], None]) -> None:
        self._target = PbiAgentStopButton.alloc().init()
        self._target.callback = on_stop
        label = AppKit.NSTextField.labelWithString_("pbi-agent is using this Mac")
        hint = AppKit.NSTextField.labelWithString_("Esc")
        hint.setTextColor_(AppKit.NSColor.secondaryLabelColor())
        button = AppKit.NSButton.buttonWithTitle_target_action_(
            "Stop", self._target, "pressed:"
        )
        row = AppKit.NSStackView.stackViewWithViews_([label, button, hint])
        row.setSpacing_(10)
        row.setEdgeInsets_((8, 14, 8, 14))
        size = row.fittingSize()
        row.setFrame_(((0, 0), size))
        background = AppKit.NSVisualEffectView.alloc().initWithFrame_(((0, 0), size))
        background.setState_(AppKit.NSVisualEffectStateActive)
        background.setWantsLayer_(True)
        background.layer().setCornerRadius_(size.height / 2)
        background.addSubview_(row)
        visible = AppKit.NSScreen.screens()[0].visibleFrame()
        origin = (
            visible.origin.x + (visible.size.width - size.width) / 2,
            visible.origin.y + visible.size.height - size.height - 8,
        )
        panel = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            (origin, size),
            AppKit.NSWindowStyleMaskBorderless
            | AppKit.NSWindowStyleMaskNonactivatingPanel,
            AppKit.NSBackingStoreBuffered,
            False,
        )
        panel.setContentView_(background)
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setLevel_(AppKit.NSScreenSaverWindowLevel)
        panel.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary
        )
        panel.setHidesOnDeactivate_(False)
        panel.setReleasedWhenClosed_(False)
        panel.setTitle_("pbi-agent stop")
        panel.orderFrontRegardless()
        self._panel = panel

    def _watch_escape(
        self, on_stop: Callable[[], None], ready: threading.Event
    ) -> None:
        own_pid = os.getpid()

        def handle(proxy: Any, kind: int, event: Any, context: Any) -> Any:
            del proxy, context
            if kind in {
                Quartz.kCGEventTapDisabledByTimeout,
                Quartz.kCGEventTapDisabledByUserInput,
            }:
                if self._tap is not None:
                    Quartz.CGEventTapEnable(self._tap, True)
                return event
            code = Quartz.CGEventGetIntegerValueField(
                event, Quartz.kCGKeyboardEventKeycode
            )
            sender = Quartz.CGEventGetIntegerValueField(
                event, Quartz.kCGEventSourceUnixProcessID
            )
            if code != ESCAPE_KEY_CODE or sender == own_pid:
                return event
            on_stop()
            # The app in front must not see this Esc, but Force Quit still works.
            return event if Quartz.CGEventGetFlags(event) & _MODIFIERS else None

        self._tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionDefault,
            Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown),
            handle,
            None,
        )
        self._loop = Quartz.CFRunLoopGetCurrent()
        ready.set()
        if self._tap is None:
            return  # The banner's button still works.
        source = Quartz.CFMachPortCreateRunLoopSource(None, self._tap, 0)
        Quartz.CFRunLoopAddSource(self._loop, source, Quartz.kCFRunLoopCommonModes)
        Quartz.CFRunLoopRun()
