"""Screenshots through GDI, encoded with GDI+."""

from __future__ import annotations

import ctypes
import tempfile
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ctypes import byref, c_float, c_void_p
from pathlib import Path
from typing import Any

from pbi_agent.computer.driver import DesktopError, Rect
from pbi_agent.computer.windows import composed, win32
from pbi_agent.computer.windows.win32 import gdi32, gdiplus, user32

JPEG_QUALITY = 85
THUMBNAIL_SIZE = (64, 36)
_JPEG_ENCODER = uuid.UUID("557cf401-1a04-11d3-9a73-0000f81ef32e")
_QUALITY = uuid.UUID("1d5be4b5-fa4a-452d-9cdd-5db35105e7eb")
_COPY = 0x00CC0020
_COPY_ALL = _COPY | 0x40000000  # With layered windows.
_SMOOTH = 4  # SetStretchBltMode
_RENDER_FULL_CONTENT = 2
_RGB_24, _RGB_32 = 0x00021808, 0x00022009
_BICUBIC, _HIGH_QUALITY, _UNIT_PIXEL, _PARAMETER_LONG = 7, 2, 2, 4


class _StartupInput(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("callback", c_void_p),
        ("no_thread", ctypes.c_int),
        ("no_codecs", ctypes.c_int),
    ]


class _EncoderParameter(ctypes.Structure):
    _fields_ = [
        ("guid", ctypes.c_byte * 16),
        ("count", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("value", c_void_p),
    ]


class _EncoderParameters(ctypes.Structure):
    """Room for exactly one parameter."""

    _fields_ = [("count", ctypes.c_uint32), ("parameter", _EncoderParameter)]


class Bitmap:
    """Pixels of ``rect`` as top-down BGRX, four bytes each."""

    def __init__(self, rect: Rect, pixels: bytearray) -> None:
        self.rect = rect
        self.width = round(rect.width)
        self.height = round(rect.height)
        self._pixels = pixels

    @classmethod
    def blank(cls, rect: Rect) -> Bitmap:
        return cls(rect, bytearray(round(rect.width) * round(rect.height) * 4))

    def jpeg(self, box: Rect, width: int, height: int) -> bytes:
        _start_gdiplus()
        buffer = (ctypes.c_char * len(self._pixels)).from_buffer(self._pixels)
        with (
            _image(self.width, self.height, self.width * 4, _RGB_32, buffer) as source,
            _image(width, height, 0, _RGB_24, None) as target,
        ):
            graphics = c_void_p()
            _check(gdiplus.GdipGetImageGraphicsContext(target, byref(graphics)))
            try:
                _check(gdiplus.GdipSetInterpolationMode(graphics, _BICUBIC))
                _check(gdiplus.GdipSetPixelOffsetMode(graphics, _HIGH_QUALITY))
                places = (0, 0, width, height, box.x, box.y, box.width, box.height)
                _check(
                    gdiplus.GdipDrawImageRectRect(
                        graphics,
                        source,
                        *(c_float(place) for place in places),
                        _UNIT_PIXEL,
                        None,
                        None,
                        None,
                    )
                )
            finally:
                gdiplus.GdipDeleteGraphics(graphics)
            return _encode(target)

    def thumbnail(self) -> bytes:
        columns, rows = THUMBNAIL_SIZE
        return bytes(
            self._pixels[
                (y * self.height // rows * self.width + x * self.width // columns) * 4
                + 1
            ]
            for y in range(rows)
            for x in range(columns)
        )

    def is_black(self) -> bool:
        if any(self.thumbnail()):  # Nearly always, and much faster.
            return False
        size = self.width * self.height
        return all(self._pixels[color::4].count(0) == size for color in range(3))

    def paste(self, other: Bitmap) -> None:
        """Draw ``other`` at its own place, cut at the edges."""
        self._copy(other.rect, other)

    def blacken(self, rect: Rect) -> None:
        self._copy(rect, None)

    def _copy(self, rect: Rect, other: Bitmap | None) -> None:
        part = self.rect.overlap(rect)
        if part is None:
            return
        length = round(part.width) * 4
        for y in range(round(part.y), round(part.bottom)):
            start = self._offset(part.x, y)
            row = b"\0" * length
            if other is not None:
                begin = other._offset(part.x, y)
                row = other._pixels[begin : begin + length]
            self._pixels[start : start + length] = row

    def _offset(self, x: float, y: float) -> int:
        return (round(y - self.rect.y) * self.width + round(x - self.rect.x)) * 4


def capture_window(hwnd: int, frame: Rect) -> Bitmap:
    """One window even when covered. ``frame`` is its visible part."""
    outer = win32.window_rect(hwnd)
    if user32.IsHungAppWindow(hwnd):
        raise DesktopError("The app is not responding.")
    with win32.units_of(hwnd):
        # An app that Windows enlarges draws itself in its own, smaller size.
        drawn = win32.window_rect(hwnd)
        if outer is None or drawn is None:
            raise DesktopError("The window closed.")
        bitmap = _render(
            outer,
            lambda dc: user32.PrintWindow(hwnd, dc, _RENDER_FULL_CONTENT),
            drawn=(round(drawn.width), round(drawn.height)),
        )
    # Windows also has invisible borders around a window for resizing it.
    shown = Bitmap.blank(frame)
    shown.paste(bitmap)
    if shown.is_black() and (picture := composed.window_pixels(hwnd)):
        width, height, pixels = picture
        whole = (width, height) == (bitmap.width, bitmap.height)
        corner = outer if whole else frame
        shown.paste(Bitmap(Rect(corner.x, corner.y, width, height), pixels))
    return shown


def capture_area(area: Rect) -> Bitmap:
    """Part of the screen as the user sees it."""
    screen = user32.GetDC(None)
    size = (round(area.width), round(area.height))
    corner = (round(area.x), round(area.y))
    try:
        return _render(
            area,
            lambda dc: gdi32.BitBlt(dc, 0, 0, *size, screen, *corner, _COPY_ALL),
            drawn=size,
        )
    finally:
        user32.ReleaseDC(None, screen)


def _render(
    rect: Rect, draw: Callable[[Any], int], *, drawn: tuple[int, int]
) -> Bitmap:
    """Let ``draw`` fill ``drawn`` pixels and fit them to ``rect``."""
    size = (round(rect.width), round(rect.height))
    with _canvas(*drawn) as (source, pixels):
        if not draw(source):
            raise DesktopError("Windows did not return a screenshot.")
        if drawn == size:
            return Bitmap(rect, _read(pixels, *size))
        with _canvas(*size) as (target, fitted):
            gdi32.SetStretchBltMode(target, _SMOOTH)
            gdi32.StretchBlt(target, 0, 0, *size, source, 0, 0, *drawn, _COPY)
            return Bitmap(rect, _read(fitted, *size))


@contextmanager
def _canvas(width: int, height: int) -> Iterator[tuple[int, int]]:
    """A device context to draw on, and the address of its pixels."""
    header = win32.BitmapInfoHeader(
        biSize=ctypes.sizeof(win32.BitmapInfoHeader),
        biWidth=width,
        biHeight=-height,  # Negative: first row on top.
        biPlanes=1,
        biBitCount=32,
    )
    pixels = c_void_p()
    bitmap = gdi32.CreateDIBSection(None, byref(header), 0, byref(pixels), None, 0)
    if not bitmap or not pixels.value:
        raise DesktopError("Windows has no memory for a screenshot.")
    memory = gdi32.CreateCompatibleDC(None)
    previous = gdi32.SelectObject(memory, bitmap)
    try:
        yield memory, pixels.value
    finally:
        gdi32.SelectObject(memory, previous)
        gdi32.DeleteDC(memory)
        gdi32.DeleteObject(bitmap)


def _read(pixels: int, width: int, height: int) -> bytearray:
    gdi32.GdiFlush()  # Drawing calls may still be waiting.
    return bytearray((ctypes.c_char * (width * height * 4)).from_address(pixels))


@contextmanager
def _image(
    width: int, height: int, stride: int, pixel_format: int, buffer: Any
) -> Iterator[c_void_p]:
    image = c_void_p()
    _check(
        gdiplus.GdipCreateBitmapFromScan0(
            width, height, stride, pixel_format, buffer, byref(image)
        )
    )
    try:
        yield image
    finally:
        gdiplus.GdipDisposeImage(image)


def _encode(image: c_void_p) -> bytes:
    quality = ctypes.c_uint32(JPEG_QUALITY)
    parameter = _EncoderParameter(
        guid=(ctypes.c_byte * 16).from_buffer_copy(_QUALITY.bytes_le),
        count=1,
        type=_PARAMETER_LONG,
        value=ctypes.addressof(quality),
    )
    parameters = _EncoderParameters(count=1, parameter=parameter)
    encoder = (ctypes.c_byte * 16).from_buffer_copy(_JPEG_ENCODER.bytes_le)
    with tempfile.TemporaryDirectory(prefix="pbi-agent-") as folder:
        path = Path(folder) / "shot.jpg"
        _check(
            gdiplus.GdipSaveImageToFile(
                image, ctypes.c_wchar_p(str(path)), byref(encoder), byref(parameters)
            )
        )
        return path.read_bytes()


_token = c_void_p()


def _start_gdiplus() -> None:
    if not _token:
        startup = _StartupInput(version=1)
        _check(gdiplus.GdiplusStartup(byref(_token), byref(startup), None))


def _check(status: int) -> None:
    if status != 0:
        raise DesktopError(f"The screenshot could not be encoded (GDI+ {status}).")
