"""Speak up when the computer needs attention, notice when the user comes back, and build the briefing."""
import ctypes
import datetime
import logging
import shutil
import threading
import time
from collections.abc import Callable

import psutil

from app.configuration.settings import Settings
from app.tools import system
from app.tools.base import ToolError

log = logging.getLogger("luk")


def _gpu() -> tuple[int, int] | None:
    try:
        temperature, load, _, _ = system.gpu_numbers()
        return temperature, load
    except ToolError:
        return None


class _LastInput(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]


def idle_seconds() -> float:
    """Time since the last key or mouse movement."""
    last = _LastInput(8)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last))
    return ((ctypes.windll.kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000


def in_full_screen() -> bool:
    """A game, a film or a presentation fills the screen."""
    state = ctypes.c_int()
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    return state.value in (2, 3, 4)


class Watch:
    """Looks once a minute, which takes about a millisecond. The same warning is not repeated for half an hour."""

    PERIOD, QUIET = 60, 1800

    def __init__(self, announce: Callable[[Callable[[], str]], None], settings: Settings, returned: Callable[[float], None] = lambda seconds: None):
        """returned(seconds) is called when keyboard or mouse move again after a long break."""
        self._announce, self._settings, self._returned = announce, settings, returned
        self.gpu_hot = False
        self._said: dict[str, float] = {}
        self._hot_for = 0
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="watch", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        away = 0.0
        while not self._stop.wait(2 if away else self.PERIOD):  # closer looks only while the user is away
            idle = idle_seconds()
            if away and idle < away:
                self._returned(away)
                away = 0.0
            elif idle >= self._settings.away_minutes * 60:
                away = idle
                if idle % self.PERIOD > 2:
                    continue
            try:
                battery, gpu = psutil.sensors_battery(), _gpu()
                self.check(gpu[0] if gpu else None, battery.percent if battery else None, battery.power_plugged if battery else True,
                           shutil.disk_usage("C:/").free / 2**30)
            except Exception:  # a failed reading must not end the watch
                log.exception("watch failed")

    def check(self, temperature: int | None, battery: float | None, plugged: bool, free_gb: float) -> None:
        self.gpu_hot = bool(temperature and temperature >= self._settings.hot)
        self._hot_for = self._hot_for + 1 if self.gpu_hot else 0
        if self._hot_for >= 2:
            self._warn("hot", f"Sir, the graphics card has reached {temperature} degrees. You may want to ease off or give it some air.")
        if battery is not None and not plugged:
            if battery <= self._settings.low_battery // 2:
                self._warn("battery very low", f"Sir, the battery is down to {battery:.0f} percent. Please plug in now.")
            elif battery <= self._settings.low_battery:
                self._warn("battery low", f"The battery is at {battery:.0f} percent, sir. You may want to plug in.")
        if free_gb < 5:
            self._warn("disk", f"Sir, only {free_gb:.0f} gigabytes are left on the main drive.")

    def _warn(self, kind: str, line: str) -> None:
        if not self._settings.warnings or time.monotonic() - self._said.get(kind, -self.QUIET) < self.QUIET:
            return
        self._said[kind] = time.monotonic()
        log.info("warning: %s", kind)
        self._announce(lambda: line)


def briefing(reminders: list[str]) -> list[str]:
    """Time, state of the computer and what is due today, in a few short sentences."""
    now = datetime.datetime.now()
    lines = [f"It is {now:%H:%M} on {now:%A}."]
    battery, gpu = psutil.sensors_battery(), _gpu()
    parts = [f"the graphics card is at {gpu[0]} degrees"] if gpu else []
    parts.append(f"memory is {psutil.virtual_memory().percent:.0f} percent full")
    if battery and not battery.power_plugged:
        parts.append(f"the battery is at {battery.percent:.0f} percent")
    state = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
    lines.append(state[0].upper() + state[1:] + ".")
    if reminders:
        lines.append(f"You have {len(reminders)} reminder{'s' if len(reminders) > 1 else ''} coming up: {'; '.join(reminders)}.")
    return lines
