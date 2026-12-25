"""Pictures from Windows.Graphics.Capture, for what GDI returns as black.

Full-screen 3D can go to the display without Windows keeping a copy that GDI
could read. This asks the part of Windows that puts the picture together. It
shows one window only, whatever covers it. It is slower, so GDI goes first.

The interfaces are called by the place of a method in their table, as documented
in ``windows.graphics.capture.interop.h``, ``d3d11.h`` and the Windows SDK.
"""

from __future__ import annotations

import ctypes
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from ctypes import byref, c_int, c_uint32, c_void_p
from importlib import import_module
from typing import Any

from pbi_agent.computer.windows import win32

FRAME_SECONDS = 1.0
_CAPTURE = "Windows.Graphics.Capture."
_HARDWARE, _SOFTWARE = 1, 5
_BGRA_SUPPORT, _SDK_VERSION, _BGRA = 0x20, 7, 87
_STAGING, _CPU_READ, _READ = 3, 0x20000, 1

# The place of a method in the table of its interface
_QUERY, _RELEASE = 0, 2
_FOR_WINDOW = 3
_SIZE, _CLOSE = 7, 6
_CREATE_POOL, _NEXT_FRAME, _CREATE_SESSION = 6, 7, 10
_START, _SET_OPTION = 6, 7
_SURFACE, _UNWRAP = 6, 3
_CREATE_TEXTURE, _TEXTURE_KIND = 5, 10
_MAP, _UNMAP, _COPY_RESOURCE = 14, 15, 47


def _id(text: str) -> Any:
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


_ITEM_INTEROP = _id("3628e81b-3cac-4c60-b7f4-23ce0e0c3356")
_ITEM = _id("79c3f95b-31f7-4ec2-a464-632ef5d30760")
_POOL_FACTORY = _id("589b103f-6bbc-5df5-a991-02e28b3b66d5")
_WITHOUT_CURSOR = _id("2c39ae40-7d2e-5044-804e-8b6799d4cf9e")
_WITHOUT_BORDER = _id("f2cdd966-22ae-5ea1-9596-3a289344c3be")
_CLOSABLE = _id("30d5a829-7fa4-4026-83bb-d75bae4ea99e")
_DXGI_DEVICE = _id("54ec77fa-1377-44e6-8c32-88fd5f44c84c")
_DIRECT_DEVICE = _id("a37624ab-8d5f-4650-9d3e-9eae3d9bc670")
_DXGI_ACCESS = _id("a9b3d012-3df2-4ee3-b8d1-8695f457d3c1")
_TEXTURE = _id("6f15aaf2-d208-4e89-9ab4-489535d34f9c")


class _Size(ctypes.Structure):
    _fields_ = [("width", c_int), ("height", c_int)]


class _TextureKind(ctypes.Structure):
    _fields_ = [
        *((name, c_uint32) for name in ("width", "height", "levels", "count")),
        *((name, c_uint32) for name in ("format", "samples", "quality", "usage")),
        *((name, c_uint32) for name in ("binding", "cpu_access", "other")),
    ]


class _Mapped(ctypes.Structure):
    _fields_ = [("data", c_void_p), ("row", c_uint32), ("slice", c_uint32)]


def window_pixels(hwnd: int) -> tuple[int, int, bytearray] | None:
    """Width, height and BGRX rows of a window, or ``None`` without a picture."""
    import_module("comtypes")  # Gets this thread ready for COM.
    # Some graphics drivers fail at this, but Windows can also do it without.
    for driver in (_HARDWARE, _SOFTWARE):
        with suppress(OSError), _Objects() as objects:
            return _capture(objects, driver, hwnd)
    return None


class _Objects:
    """COM objects, let go in reverse order."""

    def __init__(self) -> None:
        self._kept: list[c_void_p] = []

    def __enter__(self) -> _Objects:
        return self

    def __exit__(self, *_: object) -> None:
        for held in reversed(self._kept):
            _method(None, _RELEASE)(held)

    def made(self, make: Callable[[Any], object]) -> c_void_p:
        """What ``make`` puts at the address that it is given."""
        made = c_void_p()
        make(byref(made))
        return self.keep(made)

    def keep(self, made: c_void_p) -> c_void_p:
        if not made:
            raise OSError("Nothing was returned.")
        self._kept.append(made)
        return made

    def view(self, held: c_void_p, interface: Any) -> c_void_p:
        """The same object through another of its interfaces."""
        query = _method(ctypes.HRESULT, _QUERY, c_void_p, c_void_p)
        return self.made(lambda out: query(held, interface, out))


def _method(result: Any, place: int, *arguments: Any) -> Any:
    # A failed HRESULT raises OSError.
    return win32.WINFUNCTYPE(result, *arguments)(place, "method")


def _capture(objects: _Objects, driver: int, hwnd: int) -> tuple[int, int, bytearray]:
    context = c_void_p()

    def create(out: Any) -> None:
        win32.d3d11.D3D11CreateDevice(
            *(None, driver, None, _BGRA_SUPPORT, None, 0, _SDK_VERSION),
            *(out, None, byref(context)),
        )

    device = objects.made(create)
    objects.keep(context)
    item = _item(objects, hwnd)
    with _session(objects, device, item) as pool:
        frame = _frame(objects, pool)
        get_surface = _method(ctypes.HRESULT, _SURFACE, c_void_p)
        surface = objects.made(lambda out: get_surface(frame, out))
        access = objects.view(surface, _DXGI_ACCESS)
        unwrap = _method(ctypes.HRESULT, _UNWRAP, c_void_p, c_void_p)
        texture = objects.made(lambda out: unwrap(access, _TEXTURE, out))
        return _read(objects, device, context, texture)


def _item(objects: _Objects, hwnd: int) -> c_void_p:
    interop = _factory(objects, "GraphicsCaptureItem", _ITEM_INTEROP)
    create = _method(ctypes.HRESULT, _FOR_WINDOW, c_void_p, c_void_p, c_void_p)
    return objects.made(lambda out: create(interop, hwnd, _ITEM, out))


def _factory(objects: _Objects, name: str, interface: Any) -> c_void_p:
    text, full = c_void_p(), _CAPTURE + name
    win32.combase.WindowsCreateString(full, len(full), byref(text))
    try:
        return objects.made(
            lambda out: win32.combase.RoGetActivationFactory(text, interface, out)
        )
    finally:
        win32.combase.WindowsDeleteString(text)


@contextmanager
def _session(objects: _Objects, device: c_void_p, item: c_void_p) -> Iterator[c_void_p]:
    dxgi = objects.view(device, _DXGI_DEVICE)
    wrapped = objects.made(
        lambda out: win32.d3d11.CreateDirect3D11DeviceFromDXGIDevice(dxgi, out)
    )
    direct = objects.view(wrapped, _DIRECT_DEVICE)
    size = _Size()
    _method(ctypes.HRESULT, _SIZE, c_void_p)(item, byref(size))
    pools = _factory(objects, "Direct3D11CaptureFramePool", _POOL_FACTORY)
    create = _method(
        *(ctypes.HRESULT, _CREATE_POOL, c_void_p, c_int, c_int, _Size, c_void_p)
    )
    pool = objects.made(lambda out: create(pools, direct, _BGRA, 2, size, out))
    begin = _method(ctypes.HRESULT, _CREATE_SESSION, c_void_p, c_void_p)
    session = objects.made(lambda out: begin(pool, item, out))
    for option in (_WITHOUT_CURSOR, _WITHOUT_BORDER):
        with suppress(OSError):  # Older versions of Windows do not know them.
            view = objects.view(session, option)
            _method(ctypes.HRESULT, _SET_OPTION, ctypes.c_ubyte)(view, 0)
    try:
        _method(ctypes.HRESULT, _START)(session)
        yield pool
    finally:
        for held in (session, pool):
            _method(ctypes.HRESULT, _CLOSE)(objects.view(held, _CLOSABLE))


def _frame(objects: _Objects, pool: c_void_p) -> c_void_p:
    get_next = _method(ctypes.HRESULT, _NEXT_FRAME, c_void_p)
    deadline = time.monotonic() + FRAME_SECONDS
    while True:
        try:
            return objects.made(lambda out: get_next(pool, out))
        except OSError:
            if time.monotonic() > deadline:
                raise
        time.sleep(0.01)


def _read(
    objects: _Objects, device: c_void_p, context: c_void_p, texture: c_void_p
) -> tuple[int, int, bytearray]:
    kind = _TextureKind()
    _method(None, _TEXTURE_KIND, c_void_p)(texture, byref(kind))
    kind.usage, kind.cpu_access = _STAGING, _CPU_READ
    kind.binding = kind.other = 0
    create = _method(ctypes.HRESULT, _CREATE_TEXTURE, c_void_p, c_void_p, c_void_p)
    copy = objects.made(lambda out: create(device, byref(kind), None, out))
    _method(None, _COPY_RESOURCE, c_void_p, c_void_p)(context, copy, texture)
    mapped, row = _Mapped(), kind.width * 4
    _method(ctypes.HRESULT, _MAP, c_void_p, c_uint32, c_int, c_uint32, c_void_p)(
        context, copy, 0, _READ, 0, byref(mapped)
    )
    try:
        pixels = bytearray(row * kind.height)
        for y in range(kind.height):
            line = ctypes.string_at(mapped.data + y * mapped.row, row)
            pixels[y * row : (y + 1) * row] = line
    finally:
        _method(None, _UNMAP, c_void_p, c_uint32)(context, copy, 0)
    return kind.width, kind.height, pixels
