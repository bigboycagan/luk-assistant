"""The glass: what is behind the bar, softened, bent at the rim and kept calm enough to read on.

Windows' magnifier gives the screen without LUK's own window, so the bar still shows in the user's screenshots. A thread of
its own fetches and softens it, only while the bar is open, and rests while nothing behind the bar changes. The panel cuts its
piece out of that picture itself, at the moment it moves. So the glass never shows the place where it was a moment ago.
"""
import ctypes
import logging
import threading
import time
import winreg
from collections.abc import Callable
from ctypes import wintypes
from typing import NamedTuple

import cv2
import numpy as np

log = logging.getLogger("luk")
PAD = 24  # pixels around the glass that its rim can show
GRAIN = 2  # the picture is worked on at half size; it is soft anyway
_RIM, _BEND = 17.0, 20.0  # width of the curved rim, and how far it bends the light
_LIFT = np.array([[0.114, 0.587, 0.299]], np.float32)  # brightness of blue, green and red


def allowed() -> bool:
    """The user's choice under Windows settings, transparency effects."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return bool(winreg.QueryValueEx(key, "EnableTransparency")[0])
    except OSError:
        return True


class _Lens:
    """Where each point of the glass takes its light from. Depends only on the size, so it is kept."""

    def __init__(self):
        self._size, self._maps = None, None

    def __call__(self, soft: np.ndarray, right: float, down: float, wide: int, tall: int, corner: float) -> np.ndarray:
        """right and down are how far the glass lies inside the picture, in pixels of the screen."""
        if self._size != (wide, tall):
            self._size, self._maps = (wide, tall), self._bend(wide, tall, corner)
        parts = [cv2.remap(channel, xs + right / GRAIN, ys + down / GRAIN, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) for channel, (xs, ys) in zip(cv2.split(soft), self._maps)]
        return cv2.merge(parts)

    @staticmethod
    def _bend(wide: int, tall: int, corner: float) -> list:
        y, x = np.mgrid[0 : tall // GRAIN, 0 : wide // GRAIN].astype(np.float32) * GRAIN + GRAIN / 2
        dx, dy = x - wide / 2, y - tall / 2
        qx, qy = np.abs(dx) - (wide / 2 - corner), np.abs(dy) - (tall / 2 - corner)
        ox, oy = np.maximum(qx, 0), np.maximum(qy, 0)
        reach = np.hypot(ox, oy)
        inside = corner - (reach + np.minimum(np.maximum(qx, qy), 0))  # distance to the edge
        flat = reach < 1e-3
        nx = np.where(flat, qx > qy, ox / np.maximum(reach, 1e-3)) * np.sign(dx)  # the way out
        ny = np.where(flat, qx <= qy, oy / np.maximum(reach, 1e-3)) * np.sign(dy)
        bend = _BEND * np.clip(1 - inside / _RIM, 0, 1) ** 2
        # Blue bends more than red. The middle of the first point of a picture has the number 0, hence the half
        return [(((x + nx * bend * colour) / GRAIN - 0.5).astype(np.float32), ((y + ny * bend * colour) / GRAIN - 0.5).astype(np.float32)) for colour in (1.12, 1.0, 0.88)]


class View(NamedTuple):
    """A soft picture of a part of the screen, at half size, and where that part begins."""

    soft: np.ndarray
    left: int
    top: int


def soften(small: np.ndarray) -> np.ndarray:
    soft = small.astype(np.float32)
    for size in (9, 7, 5):  # three passes come close to a Gaussian blur
        soft = cv2.blur(soft, (size, size), borderType=cv2.BORDER_REPLICATE)
    return soft


class Glass:
    """Turns the soft picture into the look of the glass at one place over it. This takes 2 ms, so it is done anew for every step of a movement."""

    def __init__(self):
        self._lens, self.dark = _Lens(), True
        light = np.arange(256, dtype=np.float32)
        self._dim = (96 * (1 - np.exp(-light / 96)) + 9) / np.maximum(light, 1)  # factors for dark glass
        self._raise = 255 - 74 * (1 - np.exp(-(255 - light) / 74)) * 0.92 - light  # what is added on bright glass

    def __call__(self, view: View, left: int, top: int, wide: int, tall: int, corner: float) -> np.ndarray:
        """Returns BGRA at half size."""
        soft, x, y = view.soft, left - view.left, top - view.top
        first = [min(max(0, (at - PAD) // GRAIN), side - 1) for at, side in ((x, soft.shape[1]), (y, soft.shape[0]))]  # only the part around the glass
        soft = np.ascontiguousarray(soft[first[1] : max(first[1] + 1, (y + tall + PAD) // GRAIN + 2), first[0] : max(first[0] + 1, (x + wide + PAD) // GRAIN + 2)])
        picture = self._lens(soft, x - first[0] * GRAIN, y - first[1] * GRAIN, wide, tall, corner)
        light = cv2.transform(picture, _LIFT)
        mean = cv2.mean(light)[0]
        self.dark = mean < (150 if self.dark else 120)  # two limits, so that it does not flicker between them
        # Brightness is held back, so that the text on it stays readable, and colour with it
        level = np.clip(light, 0, 255).astype(np.uint8)
        grey = cv2.merge([light] * 3)
        strong = 0.9 if self.dark else 1.25
        picture = cv2.addWeighted(picture, strong, grey, 1 - strong, 0)
        change = cv2.merge([cv2.LUT(level, self._dim if self.dark else self._raise)] * 3)
        picture = cv2.multiply(picture, change) if self.dark else cv2.add(picture, change)
        return cv2.cvtColor(cv2.convertScaleAbs(cv2.max(picture, 0)), cv2.COLOR_BGR2BGRA)


class _Header(ctypes.Structure):
    _fields_ = [("width", wintypes.UINT), ("height", wintypes.UINT), ("format", ctypes.c_byte * 16), ("stride", wintypes.UINT), ("offset", wintypes.UINT), ("size", ctypes.c_size_t)]


_Scaling = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, ctypes.c_void_p, _Header, ctypes.c_void_p, _Header, wintypes.RECT, wintypes.RECT, wintypes.HRGN)


class _Screen:
    """The screen without one window. Everything here has to happen on one thread."""

    def __init__(self, without: int):
        self._user, self._mag = ctypes.WinDLL("user32"), ctypes.WinDLL("Magnification")
        create = self._user.CreateWindowExW
        create.restype = wintypes.HWND
        create.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
        self._user.DestroyWindow.argtypes = [wintypes.HWND]
        self._user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
        self._mag.MagSetWindowFilterList.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_int, ctypes.POINTER(wintypes.HWND)]
        self._mag.MagSetWindowSource.argtypes = [wintypes.HWND, wintypes.RECT]
        self._mag.MagSetImageScalingCallback.argtypes = [wintypes.HWND, _Scaling]
        if not self._mag.MagInitialize():
            raise OSError("the Windows magnifier does not start")
        self._host = create(0x08080020 | 0x80, "Static", "", 0x80000000, 0, 0, 8, 8, None, None, None, None)  # never shown
        self._view = create(0, "Magnifier", "", 0x50000000, 0, 0, 8, 8, self._host, None, None, None)
        self._taken, self._size = None, (8, 8)
        self._callback = _Scaling(self._take)
        windows = (wintypes.HWND * 1)(without)
        if not (self._view and self._mag.MagSetImageScalingCallback(self._view, self._callback) and self._mag.MagSetWindowFilterList(self._view, 0, 1, windows)):
            self.close()
            raise OSError("the Windows magnifier gives no picture")

    def _take(self, _window, source, header, *_rest) -> int:
        rows = np.ctypeslib.as_array((ctypes.c_ubyte * (header.height * header.stride)).from_address(source)).reshape(header.height, header.stride)
        picture = rows[:, : header.width * 4].reshape(header.height, header.width, 4)
        self._taken = cv2.resize(picture, (header.width // GRAIN, header.height // GRAIN), interpolation=cv2.INTER_AREA)[..., :3]
        return 1

    def grab(self, left: int, top: int, wide: int, tall: int) -> np.ndarray | None:
        """BGR at half size. wide and tall are even."""
        if self._size != (wide, tall):
            self._size = (wide, tall)
            for window in (self._host, self._view):
                self._user.SetWindowPos(window, None, 0, 0, wide, tall, 0x0214)  # no move of others, no focus
            self._mag.MagSetWindowSource(self._view, wintypes.RECT(left, top, left + wide, top + tall))  # the first picture in a new size is black
        self._taken = None
        self._mag.MagSetWindowSource(self._view, wintypes.RECT(left, top, left + wide, top + tall))
        return self._taken if self._taken is not None and self._taken.shape[:2] == (tall // GRAIN, wide // GRAIN) else None

    def close(self) -> None:
        self._user.DestroyWindow(self._host)
        self._mag.MagUninitialize()


def monitor(x: int, y: int) -> tuple[int, int, int, int]:
    """Left, top, right and bottom of the screen at this point."""

    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    user = ctypes.WinDLL("user32")
    user.MonitorFromPoint.restype, user.MonitorFromPoint.argtypes = wintypes.HMONITOR, [wintypes.POINT, wintypes.DWORD]
    user.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(Info)]
    info = Info(size=ctypes.sizeof(Info))
    user.GetMonitorInfoW(user.MonitorFromPoint(wintypes.POINT(x, y), 2), ctypes.byref(info))
    return info.all.left, info.all.top, info.all.right, info.all.bottom


class Backdrop:
    """Keeps a fresh picture of what is behind the bar while that is open. tell(view) is called on this object's own thread."""

    def __init__(self, window: int, tell: Callable[[View], None], most: tuple[int, int]):
        """most is the width and height that the glass can reach, in pixels. The screen is always taken in this size, because
        Windows gives a black picture after each change of size. A second one takes the whole screen while the user moves the bar."""
        self._window, self._tell, self._most = window, tell, most
        self._place: tuple | None = None
        self._moving = False
        self._news, self._stop = threading.Event(), threading.Event()
        self.failed = False
        self._thread = threading.Thread(target=self._run, name="glass", daemon=True)
        self._thread.start()

    def put(self, left: int, top: int, wide: int, tall: int, _corner: float = 0) -> None:
        """Where the glass is, in pixels of the screen."""
        if (place := (left, top, wide, tall)) != self._place:
            self._place = place
            self._news.set()

    def move(self, moving: bool) -> None:
        """The user holds the bar, or lets go of it."""
        if moving != self._moving:
            self._moving = moving
            self._news.set()

    def stop(self) -> None:
        self._stop.set()
        self._news.set()

    def _area(self) -> tuple[int, int, int, int]:
        """What has to be fetched: left, top, width and height."""
        left, top, wide, tall = self._place
        if self._moving:
            a, b, c, d = monitor(left + wide // 2, top + tall // 2)
            return a, b, (c - a) // 2 * 2, (d - b) // 2 * 2
        most = [(max(m, now) + 2 * PAD + 1) // 2 * 2 for m, now in zip(self._most, (wide, tall))]
        return left - (most[0] - wide) // 2, top - PAD, *most  # the glass widens from its middle, and downwards

    def _run(self) -> None:
        screens: list[_Screen] = []
        try:
            screens += [_Screen(self._window)]
            screens += [_Screen(self._window)]
        except OSError as error:
            log.warning("no glass: %s", error)
            self.failed = True
            for screen in screens:
                screen.close()
            return
        shown, before, misses, begun = None, None, 0, 0.0
        try:
            while not self._stop.is_set():
                self._news.clear()
                if not self._place:
                    self._news.wait()
                    continue
                begun, moving, area = time.perf_counter(), self._moving, self._area()
                small = screens[moving].grab(*area)
                if small is None:
                    misses += 1
                    if misses > 20:
                        log.warning("no glass: Windows gives no picture of the screen")
                        self.failed = True
                        return
                    self._stop.wait(0.05)
                    continue
                misses, thumb = 0, small[::3, ::3]
                if area == shown and np.array_equal(thumb, before):
                    self._news.wait(0.04)  # nothing moves behind the glass
                    continue
                shown, before = area, thumb.copy()
                left, top, wide, tall = area
                a, b, c, d = monitor(left + wide // 2, max(top, top + tall // 2))
                # Beyond the edge of the screen there is only black, which must not creep into the glass
                x, y = max(0, a - left + 1) // GRAIN, max(0, b - top + 1) // GRAIN
                inside = small[y : max(y + 1, (min(top + tall, d) - top) // GRAIN), x : max(x + 1, (min(left + wide, c) - left) // GRAIN)]
                view = View(soften(inside), left + x * GRAIN, top + y * GRAIN)
                if not self._stop.is_set():
                    self._tell(view)
                self._news.wait(max(0.002, 0.016 - (time.perf_counter() - begun)))
        except Exception:  # noqa: BLE001 - the bar works without its glass too
            log.exception("the glass broke")
            self.failed = True
        finally:
            for screen in screens:
                screen.close()
