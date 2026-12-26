"""Workshop mode: while the user codes, notice a new error in the console or editor in front, and say so without being asked."""
import difflib
import logging
import re
import threading
from collections.abc import Callable

import numpy as np

from app.tools.base import ToolError
from app.tools.checker import find_error

log = logging.getLogger("luk")
_TERMINALS = {"windowsterminal.exe", "openconsole.exe", "conhost.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "python.exe", "alacritty.exe", "wezterm-gui.exe"}
_EDITORS = {"code.exe", "cursor.exe", "windsurf.exe", "pycharm64.exe", "idea64.exe", "webstorm64.exe", "devenv.exe", "sublime_text.exe", "notepad++.exe", "idle.exe",
            "pythonw.exe", "robloxstudiobeta.exe", "zed.exe"}
_LAST = re.compile(r"^\s*((?:\w+\.)*\w*(?:Error|Exception|Interrupt))\s*:?\s*(.{0,160}?)\s*$", re.M)

_PLACE = re.compile(r'^\s*File "[^"\n]+", line \d+', re.M)


def error_in(text: str) -> tuple[str, str, int, int] | None:
    """(kind, file, line, how many) of the newest error a program printed, or None. Code that only mentions an error does not count."""
    if "Traceback" not in text and not _PLACE.search(text):  # a syntax error comes without the word Traceback
        return None
    message, name, line = find_error(text)
    kinds = [m for m in _LAST.finditer(message) if m[1] != "KeyboardInterrupt"]
    if not kinds:
        return None
    return kinds[-1][1].split(".")[-1], re.split(r"[\\/]", name)[-1], line, len(_LAST.findall(text))


def _alike(one: np.ndarray, other: np.ndarray | None) -> bool:
    """A blinking cursor changes a few cells, a new line changes many."""
    return other is not None and one.shape == other.shape and int((np.abs(one - other) > 6).sum()) <= 4


class Workshop:
    PERIOD = 3.0

    def __init__(self, screen, found: Callable[[str, str, str], None]):
        """found(line, title, text) is called with a sentence, and with what was on the screen."""
        self._screen, self._found = screen, found
        self._stop: threading.Event | None = None
        self._seen: dict[int, tuple | None] = {}  # window: its last error
        self._old: set[int] = set()  # windows that were open before the mode began

    @property
    def on(self) -> bool:
        return self._stop is not None

    def start(self) -> str:
        if self.on:
            return "Workshop mode is already on, sir."
        self._stop, self._seen, self._old = threading.Event(), {}, self._screen.open_windows()
        threading.Thread(target=self._run, args=(self._stop,), name="workshop", daemon=True).start()
        return "Workshop mode is on. I'll keep an eye on your programs and speak up when one fails."

    def stop(self) -> str:
        if not self.on:
            raise ToolError("Workshop mode is not on, sir.")
        self._stop.set()
        self._stop = None
        return "Workshop mode is off."

    def _run(self, stop: threading.Event) -> None:
        before, looked = None, None
        while not stop.wait(self.PERIOD):
            try:
                found = self._screen.glance(_TERMINALS | _EDITORS)
                if not found:
                    before = None
                    continue
                window, picture = found
                # Reading takes a second of work, so only a picture that changed and then stood still is read
                if _alike(picture, before) and not (looked and looked[0] == window and _alike(picture, looked[1])):
                    looked = window, picture
                    self.check(window, *self._screen.read_text())
                before = picture
            except ToolError:
                before = None
            except Exception:  # a window that vanishes while it is read must not end the watch
                log.exception("workshop")
                before = None

    def check(self, window: int, title: str, text: str) -> None:
        error = error_in(text)
        old_news = window in self._old and window not in self._seen  # it was there before LUK began to look
        before = self._seen.get(window)
        self._seen[window] = error
        if error is None or old_news or self._same(error, before):
            return
        kind, name, line, _ = error
        log.info("workshop: %s", kind)
        spoken = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", kind).lower()
        self._found(f"Sir, your program has stopped with {'an' if spoken[0] in 'aeiou' else 'a'} {spoken}" + (f" in line {line} of {name}." if name and line else "."), title, text)

    @staticmethod
    def _same(error: tuple, before: tuple | None) -> bool:
        """The same error, still on the screen. Reading a picture is not exact, so names may differ a little."""
        if before is None:
            return False
        alike = difflib.SequenceMatcher(None, error[0] + error[1], before[0] + before[1]).ratio() > 0.8
        return alike and error[2] == before[2] and error[3] <= before[3]
