"""The pictures that Windows shows for programs, apps and files. They come one after the other on a thread, so typing never waits for them."""
import ctypes
import logging
import queue
import threading
import uuid
from collections.abc import Callable

from PySide6.QtGui import QImage


class _Size(ctypes.Structure):
    _fields_ = [("wide", ctypes.c_long), ("tall", ctypes.c_long)]


_FACTORY = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("bcc18b79-ba16-442f-80c4-8a59c30c463b").bytes_le)
_Image = ctypes.WINFUNCTYPE(ctypes.c_long, _Size, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(3, "GetImage")
_Release = ctypes.WINFUNCTYPE(ctypes.c_ulong)(2, "Release")
_shell, _gdi = ctypes.WinDLL("shell32"), ctypes.WinDLL("gdi32")
_gdi.CreateCompatibleDC.restype = ctypes.c_void_p


def picture(name: str, size: int) -> QImage | None:
    """The icon of a path or of an app, as shell:AppsFolder\\its id."""
    factory, bitmap = ctypes.c_void_p(), ctypes.c_void_p()
    if _shell.SHCreateItemFromParsingName(ctypes.c_wchar_p(name), None, ctypes.byref(_FACTORY), ctypes.byref(factory)):
        return None
    try:
        if _Image(factory, _Size(size, size), 4, ctypes.byref(bitmap)):  # 4: only the icon, not a small view of the file
            return None
        # Read by hand: Qt's own way loses what is transparent
        head = (ctypes.c_uint32 * 10)(40, size, (-size) & 0xFFFFFFFF, 1 | 32 << 16)  # a negative height puts the first line on top
        dots, canvas = ctypes.create_string_buffer(4 * size * size), _gdi.CreateCompatibleDC(None)
        lines = _gdi.GetDIBits(ctypes.c_void_p(canvas), bitmap, 0, size, dots, head, 0)
        _gdi.DeleteDC(ctypes.c_void_p(canvas))
        if not lines:
            return None
        # Windows does not say whether the colours are already weakened where the icon is transparent. A colour above its alpha shows that they are not
        raw = dots.raw
        alpha = raw[3::4]
        plain = any(colour > cover for part in range(3) for colour, cover in zip(raw[part::4], alpha))
        image = QImage(raw, size, size, QImage.Format.Format_ARGB32 if plain else QImage.Format.Format_ARGB32_Premultiplied)
        return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    finally:
        _Release(factory)
        if bitmap:
            _gdi.DeleteObject(bitmap)


class Icons:
    def __init__(self, size: int, tell: Callable[[], None]):
        """tell() is called on the thread whenever new pictures are there."""
        self._size, self._tell = size, tell
        self._have: dict[str, QImage | None] = {}
        self._wanted: queue.SimpleQueue[str] = queue.SimpleQueue()
        threading.Thread(target=self._run, name="focus icons", daemon=True).start()

    def get(self, name: str) -> QImage | None:
        if name and name not in self._have:
            self._have[name] = None
            self._wanted.put(name)
        return self._have.get(name)

    def _run(self) -> None:
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        while True:
            name = self._wanted.get()
            try:
                self._have[name] = picture(name, self._size)
            except OSError:
                logging.getLogger("luk").info("no icon for %s", name)
            if self._wanted.empty():
                self._tell()
