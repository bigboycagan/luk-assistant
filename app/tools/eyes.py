"""LUK's eyes: a small live picture of the window in front, and a list of its controls that is ready before it is needed.

The picture is taken several times a second while LUK works or listens, and never kept. When it changes and then stands still,
the controls are read again in the background, so a click does not have to wait for them.
"""
import ctypes
import logging
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from ctypes import wintypes

import comtypes
import comtypes.client
import numpy as np
import uiautomation as ua
from comtypes import COMError

log = logging.getLogger("luk")
WIDE, HIGH = 240, 135  # the small picture
PERIOD = 0.1  # seconds between two looks
_KINDS = ("ButtonControl", "HyperlinkControl", "MenuItemControl", "TabItemControl", "ListItemControl", "CheckBoxControl", "RadioButtonControl", "ComboBoxControl",
          "EditControl", "TreeItemControl", "SplitButtonControl", "DataItemControl", "TextControl")
_NAMELESS = ("ButtonControl", "HyperlinkControl", "EditControl", "CheckBoxControl", "RadioButtonControl", "ComboBoxControl", "SplitButtonControl", "TabItemControl")  # listed even if the program gives them no name
_NAME, _TYPE, _BOX, _OFF, _VALUE = 30005, 30003, 30001, 30022, 30045  # UI Automation's numbers for the properties

_user, _gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
_user.GetDC.restype = _gdi.CreateCompatibleDC.restype = _gdi.CreateCompatibleBitmap.restype = _gdi.SelectObject.restype = ctypes.c_void_p
_user.GetDC.argtypes, _user.ReleaseDC.argtypes = [ctypes.c_void_p], [ctypes.c_void_p, ctypes.c_void_p]
_gdi.CreateCompatibleDC.argtypes = _gdi.DeleteDC.argtypes = _gdi.DeleteObject.argtypes = [ctypes.c_void_p]
_gdi.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
_gdi.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_gdi.SetStretchBltMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
_gdi.StretchBlt.argtypes = [ctypes.c_void_p, *[ctypes.c_int] * 4, ctypes.c_void_p, *[ctypes.c_int] * 4, wintypes.DWORD]
_gdi.GetBitmapBits.argtypes = [ctypes.c_void_p, wintypes.LONG, ctypes.c_void_p]
_user.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]


def small_picture(handle: int) -> np.ndarray | None:
    """The window as it is on the screen, in grey and small. Windows shrinks it, so this takes a few milliseconds."""
    box = wintypes.RECT()
    if not _user.GetWindowRect(handle, ctypes.byref(box)) or box.right <= box.left:
        return None
    screen = _user.GetDC(None)
    memory = _gdi.CreateCompatibleDC(screen)
    bitmap = _gdi.CreateCompatibleBitmap(screen, WIDE, HIGH)
    before = _gdi.SelectObject(memory, bitmap)
    try:
        _gdi.SetStretchBltMode(memory, 3)  # drops lines instead of averaging: quick, and a change still shows
        if not _gdi.StretchBlt(memory, 0, 0, WIDE, HIGH, screen, box.left, box.top, box.right - box.left, box.bottom - box.top, 0x00CC0020):
            return None
        raw = np.empty(WIDE * HIGH * 4, np.uint8)
        _gdi.GetBitmapBits(bitmap, raw.nbytes, raw.ctypes.data)
        return raw.reshape(HIGH, WIDE, 4)[..., :3].astype(np.int16).sum(axis=2) // 3
    finally:
        _gdi.SelectObject(memory, before)
        _gdi.DeleteObject(bitmap)
        _gdi.DeleteDC(memory)
        _user.ReleaseDC(None, screen)


def differ(one: np.ndarray | None, other: np.ndarray | None) -> bool:
    """A blinking cursor or a clock changes a few points only."""
    return one is None or other is None or int((np.abs(one - other) > 10).sum()) > 24


def open_page(pages: list[tuple[str, str, object, bool]]) -> tuple[str, str, list]:
    """(title, address, boxes) of the page that the user reads. pages are (title, address, box, hidden) of all documents in the window.
    Some browsers draw their own buttons as a page too, with an address on this PC. That one does not count if there is another."""
    web = [p for p in pages if re.match(r"https?://(?!(?:[\w-]+\.)*localhost\b)", p[1])]
    if not web:
        return "", "", [p[2] for p in pages]
    area = lambda p: (p[2].right - p[2].left) * (p[2].bottom - p[2].top)  # noqa: E731
    first = max(web, key=lambda p: (not p[3], area(p)))
    return first[0], first[1], [p[2] for p in web if not p[3] or p is first]


class Reader:
    """Lists the controls of a window with one request to Windows. Belongs to the thread that made it."""

    def __init__(self):
        core = ua.uiautomation._AutomationClient.instance().UIAutomationCore
        self._client = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=core.IUIAutomation)
        kinds = {getattr(ua.ControlType, k): k.removesuffix("Control").lower() for k in _KINDS}
        self._names, wanted = kinds, None
        self._nameless = {getattr(ua.ControlType, k) for k in _NAMELESS}
        for kind in kinds:
            one = self._client.CreatePropertyCondition(_TYPE, kind)
            wanted = self._client.CreateOrCondition(wanted, one) if wanted else one
        self._wanted = self._client.CreateAndCondition(wanted, self._client.CreatePropertyCondition(_OFF, False))
        self._pages = self._client.CreatePropertyCondition(_TYPE, ua.ControlType.DocumentControl)
        self._request = self._client.CreateCacheRequest()
        self._request.TreeFilter = self._client.RawViewCondition  # plain texts are left out of the usual view
        for one in (_NAME, _TYPE, _BOX):
            self._request.AddProperty(one)
        self._about = self._client.CreateCacheRequest()
        self._about.TreeFilter = self._client.RawViewCondition
        for one in (_NAME, _BOX, _OFF, _VALUE):
            self._about.AddProperty(one)
        self.page = "", ""  # title and address of the page in the window that was read last

    def controls(self, handle: int) -> list[tuple[str, str, int, int, bool, int, int]]:
        """(name, kind, x, y, whether it is inside a page, width, height) of everything that can be seen."""
        window = self._client.ElementFromHandle(handle)
        area = window.CurrentBoundingRectangle
        found, pages = window.FindAllBuildCache(4, self._wanted, self._request), window.FindAllBuildCache(4, self._pages, self._about)
        documents = [pages.GetElement(i) for i in range(pages.Length)]
        title, address, sheets = open_page([((d.CachedName or "").strip(), str(d.GetCachedPropertyValue(_VALUE) or ""), d.CachedBoundingRectangle, bool(d.GetCachedPropertyValue(_OFF))) for d in documents])
        self.page = title, address
        spots, seen = [], set()
        for i in range(found.Length):
            element = found.GetElement(i)
            name, box = (element.CachedName or "").strip(), element.CachedBoundingRectangle
            x, y = (box.left + box.right) // 2, (box.top + box.bottom) // 2
            if not name and element.CachedControlType not in self._nameless or box.right - box.left < 3 or box.bottom - box.top < 3 or not (area.left <= x <= area.right and area.top <= y <= area.bottom):
                continue
            if (name, x // 8, y // 8) not in seen:
                seen.add((name, x // 8, y // 8))
                spots.append((name[:120], self._names[element.CachedControlType], x, y, any(s.left <= x <= s.right and s.top <= y <= s.bottom for s in sheets), box.right - box.left, box.bottom - box.top))
        return spots


class Eyes:
    def __init__(self, front: Callable[[], int]):
        """front() is the handle of the window that the user has in front, or 0."""
        self._front, self._lock = front, threading.Condition()
        self._until = 0.0  # when LUK may close its eyes
        self._picture: np.ndarray | None = None
        self._handle = 0
        self._changed = 0.0  # when the picture last changed
        self._list: tuple[int, float, list] | None = None  # (window, when it was read, controls)
        self._page = 0, "", ""  # (window, title, address) of the page in it
        self._looks: deque[float] = deque(maxlen=50)
        self._awake = threading.Event()
        self._thread: threading.Thread | None = None

    def watch(self, seconds: float) -> None:
        """Keep looking for so long."""
        self._until = max(self._until, time.monotonic() + seconds)
        self._awake.set()
        if not self._thread:
            self._thread = threading.Thread(target=self._run, name="eyes", daemon=True)
            self._thread.start()

    def rest(self) -> None:
        self._until = 0.0

    @property
    def rate(self) -> float:
        """Looks per second at the moment."""
        looks = list(self._looks)
        return (len(looks) - 1) / (looks[-1] - looks[0]) if len(looks) > 2 and looks[-1] > looks[0] else 0.0

    def _run(self) -> None:
        with ua.UIAutomationInitializerInThread():
            reader = None
            while True:
                if time.monotonic() > self._until:
                    self._awake.clear()
                    self._picture, self._list = None, None
                    self._looks.clear()
                    if time.monotonic() > self._until:
                        self._awake.wait()
                begun = time.monotonic()
                try:
                    reader = reader or Reader()
                    self._look(reader)
                except (COMError, OSError, ValueError, AttributeError) as error:  # a window that closes in the middle
                    log.debug("eyes: %s", error)
                time.sleep(max(0.01, PERIOD - (time.monotonic() - begun)))

    def _look(self, reader: Reader) -> None:
        handle = self._front()
        picture, now = small_picture(handle) if handle else None, time.monotonic()
        self._looks.append(now)
        with self._lock:
            if handle != self._handle or differ(picture, self._picture):
                self._changed = now
            self._handle, self._picture = handle, picture
            self._lock.notify_all()
            due = handle and now - self._changed >= 0.15 and (not self._list or self._list[0] != handle or self._list[1] < self._changed)
        if due:
            spots = reader.controls(handle)
            with self._lock:
                self._list = handle, now, spots
                self._page = handle, *getattr(reader, "page", ("", ""))
                self._lock.notify_all()

    def controls(self, handle: int) -> list | None:
        """The list that is ready, if the window has not changed since it was read."""
        with self._lock:
            if self._list and self._list[0] == handle == self._handle and self._list[1] >= self._changed and time.monotonic() < self._until and self._looks and time.monotonic() - self._looks[-1] < 0.6:
                return self._list[2]
        return None

    def page(self, handle: int) -> tuple[str, str] | None:
        """(title, address) of the page that is open in this window, two empty ones if it has none, and None if that is not known."""
        with self._lock:
            fresh = self._list and self._list[0] == handle == self._handle and self._list[1] >= self._changed and time.monotonic() < self._until
            return self._page[1:] if fresh and self._page[0] == handle else None

    def effect(self, handle: int, before: np.ndarray | None, area: tuple[int, int, int, int], longest: float = 1.5) -> bool | None:
        """Whether the window looks different from the picture before. None if only what lies in area (x, y, width, height) does: a button
        that lights up has not done anything yet. A page may need a moment, so it waits that long before it says no."""
        end, inside = time.monotonic() + longest, False
        while True:
            box, now = wintypes.RECT(), small_picture(handle) if handle == self._front() else None
            if before is None or now is None or not _user.GetWindowRect(handle, ctypes.byref(box)):
                return True  # another window is in front, so something has happened
            wide, high = WIDE / max(1, box.right - box.left), HIGH / max(1, box.bottom - box.top)
            left, top = int((area[0] - area[2] / 2 - 8 - box.left) * wide), int((area[1] - area[3] / 2 - 8 - box.top) * high)
            right, bottom = int((area[0] + area[2] / 2 + 8 - box.left) * wide) + 2, int((area[1] + area[3] / 2 + 8 - box.top) * high) + 2
            changed = np.abs(now - before) > 10
            whole = int(changed.sum())
            within = int(changed[max(0, top):max(0, bottom), max(0, left):max(0, right)].sum())
            if whole - within > 12:
                return True
            inside = within > 3
            if time.monotonic() > end:
                return None if inside or whole > 3 else False
            time.sleep(0.05)

    def settle(self, since: float, react: float = 0.35, longest: float = 2.0, still: float = 0.2) -> bool:
        """After an action at the time since: wait for a change, and then until the picture stands still. False if nothing changed."""
        self.watch(5)
        end = since + longest
        with self._lock:
            while time.monotonic() < end:
                now = time.monotonic()
                if self._changed > since:
                    if now - self._changed >= still:
                        return True
                elif now - since > react:
                    return False
                self._lock.wait(0.05)
        return self._changed > since
