"""Search in the Spotify app and play what fits best. The app itself is read, so there is no key, no account and no fee."""
import difflib
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from urllib.parse import quote

import comtypes
import comtypes.client
import psutil
import uiautomation as ua
from comtypes import COMError

log = logging.getLogger("luk")
_SONG = re.compile(r"\b(?:song|şarkı)\b", re.I)
_PLAY = re.compile(r"(?:play|çal|oynat)\b", re.I)
_PAUSE = re.compile(r"(?:pause|duraklat)\b", re.I)
_LETTERS = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.replace("İ", "i").lower().translate(_LETTERS)))


def _alike(one: str, other: str) -> float:
    return difflib.SequenceMatcher(None, _plain(one), _plain(other), autojunk=False).ratio()


def same(one: str, other: str) -> bool:
    return _plain(one) == _plain(other)


def begins(playing: str, title: str) -> bool:
    """Spotify adds things such as '- Remastered 2009' to a title."""
    return _plain(playing).startswith(_plain(title))


def fit(wanted: str, row: tuple[str, str, bool]) -> float:
    """How well a row fits the words, from 0 to 1. A row is (title, artists, whether it is a song)."""
    asked, (title, artists, _) = re.sub(r"\s+(?:by|from)\s+", " ", wanted, flags=re.I), row
    return max(_alike(asked, title), _alike(asked, f"{title} {artists}"), _alike(asked, f"{artists} {title}"))


def best(wanted: str, rows: list[tuple[str, str, bool]]) -> int:
    """The row that fits best. Spotify's own order counts too."""
    return max(range(len(rows)), key=lambda at: fit(wanted, rows[at]) + (0.06 if rows[at][2] else 0) - 0.02 * at + (0.15 if at == 0 else 0))


class _Page:
    """The window of the app, seen through Windows' own accessibility interface."""

    def __init__(self):
        core = ua.uiautomation._AutomationClient.instance().UIAutomationCore
        self._core = core
        # One of its own for each search: the shared one belongs to whichever thread came first
        self._client = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=core.IUIAutomation)

    def _all(self, element, kind: int = 0, scope: int = 4) -> list:
        """Every element of a kind inside this one. Windows searches itself, which is far quicker than walking the tree."""
        wanted = self._client.CreatePropertyCondition(ua.PropertyId.ControlTypeProperty, kind) if kind else self._client.CreateTrueCondition()
        found = element.FindAll(scope, wanted)
        return [found.GetElement(i) for i in range(found.Length)]

    def results(self):
        """The table of results that the app shows."""
        ids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "spotify.exe"}
        for window in self._all(self._client.GetRootElement(), scope=2):
            if window.CurrentProcessId in ids:
                for table in self._all(window, ua.ControlType.DataGridControl):
                    if (table.CurrentName or "").lower() in ("search results", "arama sonuçları"):
                        return table
        return None

    def rows(self, table) -> list[tuple[tuple[str, str, bool], object]]:
        """The first rows and the play button of each."""
        rows = []
        for row in self._all(table, scope=2)[:9]:
            button = next((b for b in self._all(row, ua.ControlType.ButtonControl) if _PLAY.match(b.CurrentName or "") or _PAUSE.match(b.CurrentName or "")), None)
            title = row.CurrentName or ""
            if not button or not title:
                continue
            links = [link.CurrentName or "" for link in self._all(row, ua.ControlType.HyperlinkControl)]
            cells = " ".join(c.CurrentName or "" for c in self._all(row, ua.ControlType.DataItemControl)).replace(title, " ")
            rows.append(((title, " ".join(x for x in links if x != title), bool(_SONG.search(cells))), button))
        return rows

    def press(self, button) -> None:
        button.GetCurrentPattern(ua.PatternId.InvokePattern).QueryInterface(self._core.IUIAutomationInvokePattern).Invoke()


# What a button says can be old while other windows cover Spotify, so "pause" counts as well
_LIKED = re.compile(r"(?:play|çal|pause|duraklat)\b\W*(?:liked songs|beğenilen şarkılar)|(?:liked songs|beğenilen şarkılar)\W*(?:play|çal|pause|duraklat)", re.I)


def play_liked(stop: Callable[[], bool] = lambda: False, patience: float = 15) -> bool:
    """Press the button of the user's Liked Songs. If they are playing already, that pauses them."""
    if threading.current_thread() is not threading.main_thread():
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    page, until = _Page(), time.monotonic() + patience
    os.startfile("spotify:collection:tracks")
    time.sleep(1)
    while time.monotonic() < until and not stop():
        try:
            ids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "spotify.exe"}
            for window in page._all(page._client.GetRootElement(), scope=2):
                if window.CurrentProcessId in ids:
                    buttons = page._all(window, ua.ControlType.ButtonControl)
                    if button := next((b for b in buttons if _LIKED.match(b.CurrentName or "")), None):
                        page.press(button)
                        return True
        except (COMError, ValueError, AttributeError) as error:
            log.info("Spotify page: %s", error)
        time.sleep(0.4)
    return False


def play(song: str, stop: Callable[[], bool] = lambda: False, patience: float = 15) -> tuple[str, bool] | None:
    """Search and press play. Returns (title, whether its button said that it plays already), or None if no result appeared."""
    begun, before, old = time.monotonic(), None, []
    if threading.current_thread() is not threading.main_thread():
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    if any((p.info["name"] or "").lower() == "spotify.exe" for p in psutil.process_iter(["name"])):
        patience = min(patience, 9)  # only a Spotify that has to start first needs longer
    page = _Page()
    try:  # what the app still shows from the last search
        old = [row for row, _ in page.rows(table)] if (table := page.results()) else []
    except (COMError, ValueError, AttributeError):
        pass
    link, again = "spotify:search:" + quote(song), False
    os.startfile(link)
    opened = time.monotonic()
    while time.monotonic() - begun < patience and not stop():
        time.sleep(0.4)
        try:
            rows = page.rows(table) if (table := page.results()) else []
            names = [row for row, _ in rows]
            # Neither the title nor the search field of the page can be trusted to name the search that is shown, but the list can
            waited, fits = time.monotonic() - opened, bool(rows) and fit(song, names[best(song, names)]) >= 0.45
            if waited > 3 and not again and not (fits and names != old):
                again = True
                os.startfile(link)  # now and then the app shows a search only after the next one
            stale = not rows or not fits and (names == old or waited < 6) or names == old and waited < 2.5
            if stale or names != before:  # wait until the list stands still
                before = names
                continue
            at = best(song, names)
            button = rows[at][1]
            playing = bool(_PAUSE.match(button.CurrentName or ""))
            if not playing:
                page.press(button)
            log.info("Spotify: chose %d of %d", at + 1, len(names))
            return names[at][0], playing
        except (COMError, ValueError, AttributeError) as error:  # the page is still building itself
            log.info("Spotify page: %s", error)
            before = None
    return None
