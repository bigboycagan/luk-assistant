"""What Focus can do at once: windows, apps, files, shortcuts and actions, found while the user types. No model is asked here."""
import ctypes
import os
import re
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass, field

from app.memory.store import Store
from app.tools.apps import ALIASES, EXECUTABLES, plain

_user, _dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")  # their own handles, so that no other part's argument types change them
_user.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_user.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
_user.GetWindow.restype = wintypes.HWND
_user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
_user.GetForegroundWindow.restype = wintypes.HWND
_EACH = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
_SKIP = {"Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"}
# (key, title, more words to find it by, tool, arguments)
ACTIONS = [
    ("pause", "Play or pause", "music stop resume", "control_media", {"action": "toggle"}),
    ("next", "Next song", "skip track", "control_media", {"action": "next"}),
    ("previous", "Previous song", "back track", "control_media", {"action": "previous"}),
    ("mute", "Mute", "sound volume silent", "change_volume", {"level": "mute"}),
    ("unmute", "Sound on", "unmute volume", "change_volume", {"level": "unmute"}),
    ("louder", "Louder", "volume up sound", "change_volume", {"level": "up"}),
    ("quieter", "Quieter", "volume down sound", "change_volume", {"level": "down"}),
    ("lock", "Lock the PC", "screen", "run_approved_command", {"command": "lock"}),
    ("stats", "How the PC is doing", "cpu ram memory temperature", "get_system_stats", {}),
    ("tasks", "My tasks", "list to-do", "list_tasks", {}),
    ("reminders", "My reminders", "timer alarm", "list_reminders", {}),
]
PLACES = [("luk", "Talk to LUK", "luk assistant voice"), ("mark", "Open Mark", "mark code project"), ("settings", "LUK\u2019s settings", "options")]


@dataclass
class Item:
    kind: str  # "window", "app", "file", "folder", "link", "action", "place", or "do" for the words as they are
    title: str
    about: str = ""
    what: object = None  # the handle, the path, the action's (tool, arguments)
    program: str = ""  # where its icon comes from
    words: str = field(default="", repr=False)

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.title if self.kind != 'window' else self.program}".lower()


def front() -> int:
    return _user.GetForegroundWindow() or 0


def _program(handle: int, known: dict[int, str]) -> str:
    owner = wintypes.DWORD()
    _user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
    if owner.value not in known:
        path = ""
        if process := ctypes.windll.kernel32.OpenProcess(0x1000, False, owner.value):
            text, size = ctypes.create_unicode_buffer(520), wintypes.DWORD(520)
            if ctypes.windll.kernel32.QueryFullProcessImageNameW(process, 0, text, ctypes.byref(size)):
                path = text.value
            ctypes.windll.kernel32.CloseHandle(process)
        known[owner.value] = path
    return known[owner.value]


def windows() -> list[tuple[int, str, str]]:
    """(handle, title, program) of every window that Alt+Tab would show, the last used one first."""
    found, known, mine = [], {}, os.getpid()
    title, name, hidden = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(64), ctypes.c_int()

    def each(handle, _) -> bool:
        if not _user.IsWindowVisible(handle) or not _user.GetWindowTextLengthW(handle):
            return True
        style = _user.GetWindowLongPtrW(handle, -20)
        if style & 0x80 or _user.GetWindow(handle, 4) and not style & 0x40000:  # a tool window, or one that belongs to another
            return True
        _dwm.DwmGetWindowAttribute(wintypes.HWND(handle), 14, ctypes.byref(hidden), 4)  # on another desktop, or a sleeping store app
        _user.GetClassNameW(handle, name, 64)
        if hidden.value or name.value in _SKIP:
            return True
        owner = wintypes.DWORD()
        _user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value != mine:
            _user.GetWindowTextW(handle, title, 256)
            found.append((handle, title.value, _program(handle, known)))
        return True

    _user.EnumWindows(_EACH(each), 0)
    return found


def go_to(handle: int) -> bool:
    """Bring a window to the front. Windows allows that to the program in front, and to the one that pressed the last key."""
    if not _user.IsWindow(handle):
        return False
    if _user.IsIconic(handle):
        _user.ShowWindow(handle, 9)
    if _user.SetForegroundWindow(handle) and front() == handle:
        return True
    _user.keybd_event(0xE8, 0, 0, 0)  # a key that means nothing to any program
    _user.keybd_event(0xE8, 0, 2, 0)
    _user.SetForegroundWindow(handle)
    until = time.monotonic() + 0.3
    while front() != handle and time.monotonic() < until:
        time.sleep(0.005)
    return front() == handle


def fit(typed: str, title: str, more: str = "") -> float:
    """How well what is typed fits a name, 0 for not at all. The beginning of the name counts most, then beginnings of words, then initials."""
    name = plain(title)
    if name == typed:
        return 100
    if more and len(typed) > 1 and (first := more.split()[0]).startswith(typed):
        return 96 if first == typed else 60
    if name.startswith(typed):
        return 90 - min(20, len(name) - len(typed)) / 4
    parts, wanted = name.split(), typed.split()
    if all(any(p.startswith(w) for p in parts) for w in wanted):
        return 76 - min(20, len(name) - len(typed)) / 4
    if len(typed) > 1 and "".join(p[0] for p in parts).startswith(typed.replace(" ", "")):
        return 62
    if len(typed) > 2 and typed in name:
        return 50
    if more and all(any(p.startswith(w) for p in more.split()) for w in wanted):
        return 44
    if len(typed) > 3 and re.search(".{0,2}".join(map(re.escape, typed.replace(" ", ""))), name):
        return 30  # letters left out
    return 0


class Finder:
    def __init__(self, favourites: Callable[[], dict[str, str]]):
        self._favourites = favourites
        self._used = Store("focus_used", {})  # key: [times, last time]
        self.apps: list[tuple[str, str]] = [tuple(a) for a in Store("apps", []).value]  # until LUK's own list is there
        self.windows: list[Item] = []
        self._fixed: list[Item] = []

    def refresh(self, tools=None) -> None:
        """Just before Focus opens: the windows of now. It takes a few milliseconds."""
        self.windows = [Item("window", title, os.path.basename(program).removesuffix(".exe"), handle, program) for handle, title, program in windows()]
        if tools and tools.apps._apps is not self.apps:
            self.apps = tools.apps._apps
        self._fixed = [Item("app", name, "", app_id, words=self._nicknames(name, app_id)) for name, app_id in self.apps]
        self._fixed += [Item("app", name.title(), "", app_id) for name, app_id in EXECUTABLES.items()]
        self._fixed += [Item("link", name, re.sub(r"^https?://(www\.)?", "", link)[:60], name) for name, link in self._favourites().items()]
        self._fixed += [Item("action", title, "", (tool, arguments), words=more) for _, title, more, tool, arguments in ACTIONS]
        self._fixed += [Item("place", title, "", key, words=more) for key, title, more in PLACES]

    def _nicknames(self, name: str, app_id: str) -> str:
        """English names for apps that Windows lists in another language."""
        low = app_id.lower()
        return " ".join(spoken for spoken, part in ALIASES.items() if part in low or part == name.lower())

    def find(self, text: str, most: int = 7) -> list[Item]:
        """The best fits for what is typed, best first. Without words: the other windows, and what is used often."""
        typed = plain(text)
        if not typed:
            often = sorted((i for i in self._fixed if i.key in self._used.value), key=self._habit, reverse=True)[:3]
            return [*self.windows[1 : most - len(often) + 1], *often] or self._fixed[-len(PLACES) :]
        scored = []
        for item in (*self.windows, *self._fixed):
            score = fit(typed, item.title, item.words)
            if item.kind == "window":
                score = max(score, fit(typed, item.about) - 2) + 3 * bool(score)
            if score:
                scored.append((score + min(14, self._habit(item)), item))
        scored.sort(key=lambda pair: -pair[0])
        return [item for _, item in scored[:most]]

    def window(self, name: str) -> int:
        """The open window that somebody means by this name, or 0."""
        wanted = plain(name)
        self.windows = [Item("window", title, os.path.basename(program).removesuffix(".exe"), handle, program) for handle, title, program in windows()]
        for spoken in (wanted,):
            app = next((app_id for words, app_id in ALIASES.items() if words == spoken), "")
            scored = [(max(fit(spoken, i.about), fit(spoken, i.title) - 1, 80 if app and app in plain(i.about) else 0), -n, i.what) for n, i in enumerate(self.windows)] if spoken else []
            if scored and max(scored)[0] >= 48:
                return max(scored)[2]
        return 0

    def _habit(self, item: Item) -> float:
        times, last = self._used.value.get(item.key, (0, 0))
        return 4 * min(times, 8) ** 0.5 / (1 + (time.time() - last) / 864000) if times else 0.0

    def used(self, item: Item) -> None:
        if item.kind in ("do", "file", "folder"):
            return
        times, _ = self._used.value.get(item.key, (0, 0))
        kept = {**self._used.value, item.key: [times + 1, time.time()]}
        self._used.set(dict(sorted(kept.items(), key=lambda pair: -pair[1][1])[:200]))
