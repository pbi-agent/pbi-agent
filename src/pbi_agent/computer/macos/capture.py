"""Screenshots through ScreenCaptureKit, including windows other windows cover."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from pbi_agent.computer.driver import DesktopError, Rect
from pbi_agent.computer.macos.frameworks import Foundation, Quartz, ScreenCaptureKit

JPEG_QUALITY = 0.85
THUMBNAIL_SIZE = (64, 36)
CAPTURE_TIMEOUT_SECONDS = 10


class MacCapture:
    def __init__(self, image: Any, rect: Rect) -> None:
        self._image = image
        self.rect = rect
        self.width: int = Quartz.CGImageGetWidth(image)
        self.height: int = Quartz.CGImageGetHeight(image)

    def jpeg(self, box: Rect, width: int, height: int) -> bytes:
        region = Quartz.CGImageCreateWithImageInRect(
            self._image, ((box.x, box.y), (box.width, box.height))
        )
        if region is None:
            raise DesktopError("That region is empty.")
        context = Quartz.CGBitmapContextCreate(
            None,
            width,
            height,
            8,
            0,
            Quartz.CGColorSpaceCreateDeviceRGB(),
            Quartz.kCGImageAlphaNoneSkipLast,
        )
        area = ((0, 0), (width, height))
        # Rounded window corners are transparent; JPEG would turn them black.
        Quartz.CGContextSetRGBFillColor(context, 1, 1, 1, 1)
        Quartz.CGContextFillRect(context, area)
        Quartz.CGContextSetInterpolationQuality(context, Quartz.kCGInterpolationHigh)
        Quartz.CGContextDrawImage(context, area, region)
        data = Foundation.NSMutableData.data()
        destination = Quartz.CGImageDestinationCreateWithData(
            data, "public.jpeg", 1, None
        )
        Quartz.CGImageDestinationAddImage(
            destination,
            Quartz.CGBitmapContextCreateImage(context),
            {Quartz.kCGImageDestinationLossyCompressionQuality: JPEG_QUALITY},
        )
        if not Quartz.CGImageDestinationFinalize(destination):
            raise DesktopError("The screenshot could not be encoded.")
        return bytes(data)

    def thumbnail(self) -> bytes:
        width, height = THUMBNAIL_SIZE
        pixels = bytearray(width * height)
        context = Quartz.CGBitmapContextCreate(
            pixels,
            width,
            height,
            8,
            width,
            Quartz.CGColorSpaceCreateDeviceGray(),
            Quartz.kCGImageAlphaNone,
        )
        Quartz.CGContextDrawImage(context, ((0, 0), (width, height)), self._image)
        return bytes(pixels)


def capture_window(window_id: int) -> MacCapture:
    """One window as it is, even when covered or partly off screen."""
    window = _find(_content().windows(), "windowID", window_id)
    window_filter = (
        ScreenCaptureKit.SCContentFilter.alloc().initWithDesktopIndependentWindow_(
            window
        )
    )
    frame = _rect(window.frame())
    return _capture(window_filter, frame, None)


def capture_windows(window_ids: list[int], area: Rect, display_id: int) -> MacCapture:
    """Several windows of one app (a menu over its window) in their real places."""
    content = _content()
    display = _find(content.displays(), "displayID", display_id)
    windows = [w for w in content.windows() if w.windowID() in window_ids]
    display_filter = (
        ScreenCaptureKit.SCContentFilter.alloc().initWithDisplay_includingWindows_(
            display, windows
        )
    )
    frame = _rect(display.frame())
    area = area.overlap(frame) or frame
    return _capture(
        display_filter, area, Rect(area.x - frame.x, area.y - frame.y, *_size(area))
    )


def capture_display(display_id: int, hidden_ids: set[int]) -> MacCapture:
    content = _content()
    display = _find(content.displays(), "displayID", display_id)
    hidden = [w for w in content.windows() if w.windowID() in hidden_ids]
    display_filter = (
        ScreenCaptureKit.SCContentFilter.alloc().initWithDisplay_excludingWindows_(
            display, hidden
        )
    )
    return _capture(display_filter, _rect(display.frame()), None, cursor=True)


def _capture(
    content_filter: Any, area: Rect, source: Rect | None, *, cursor: bool = False
) -> MacCapture:
    scale = float(content_filter.pointPixelScale())
    config = ScreenCaptureKit.SCStreamConfiguration.alloc().init()
    config.setWidth_(max(1, round(area.width * scale)))
    config.setHeight_(max(1, round(area.height * scale)))
    config.setShowsCursor_(cursor)
    config.setIgnoreShadowsSingleWindow_(True)
    if source is not None:
        config.setSourceRect_(((source.x, source.y), _size(source)))
    manager = ScreenCaptureKit.SCScreenshotManager
    image = _wait(
        lambda done: manager.captureImageWithFilter_configuration_completionHandler_(
            content_filter, config, done
        )
    )
    return MacCapture(image, area)


def _content() -> Any:
    shareable = ScreenCaptureKit.SCShareableContent
    return _wait(
        lambda done: (
            shareable.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(
                False, True, done
            )
        )
    )


def _wait(start: Callable[[Callable[[Any, Any], None]], None]) -> Any:
    """Turn a completion-handler call into a plain one."""
    outcome: list[Any] = []
    finished = threading.Event()

    def done(value: Any, error: Any) -> None:
        outcome.extend((value, error))
        finished.set()

    start(done)
    if not finished.wait(CAPTURE_TIMEOUT_SECONDS):
        raise DesktopError("macOS did not return a screenshot in time.")
    value, error = outcome
    if error is not None or value is None:
        reason = error.localizedDescription() if error is not None else "no image"
        raise DesktopError(f"macOS refused the screenshot: {reason}")
    return value


def _find(items: Any, attribute: str, wanted: int) -> Any:
    for item in items:
        if getattr(item, attribute)() == wanted:
            return item
    raise DesktopError("The window or display is no longer available.")


def _rect(frame: Any) -> Rect:
    return Rect(frame.origin.x, frame.origin.y, frame.size.width, frame.size.height)


def _size(rect: Rect) -> tuple[float, float]:
    return rect.width, rect.height
