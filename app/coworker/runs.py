"""Programs that Mark starts: short ones end in a moment, long ones go on in the background while Mark waits for them."""
import ctypes
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from app.coworker.server import _Leash

log = logging.getLogger("luk")
LONGEST = 2 * 60 * 60  # seconds for one long run
MOST_OUTPUT = 50 << 20  # bytes: an endless loop that prints must not fill the disk
AT_ONCE = 3
LOOK = 5.0  # seconds between two looks at how hard a run works
_STEP = re.compile(r"(?<![\d.:/-])(\d{1,7})\s*(?:/|of)\s*(\d{1,7})(?![\d.:/-])")
_PART = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s?%")


class _Used(ctypes.Structure):
    _fields_ = [("user", ctypes.c_int64), ("kernel", ctypes.c_int64), ("a", ctypes.c_int64), ("b", ctypes.c_int64),
                ("faults", ctypes.c_uint32), ("total", ctypes.c_uint32), ("active", ctypes.c_uint32), ("ended", ctypes.c_uint32)]


def clock(seconds: float) -> str:
    return f"{seconds:.0f} s" if seconds < 90 else f"{seconds / 60:.0f} min"


class Run:
    """One program with everything it starts. Its output goes to a file that can be read meanwhile."""

    def __init__(self, title: str, command: list[str], folder: Path, env: dict, text: str = ""):
        self.title, self.begun, self.why, self.code = title, time.monotonic(), "", None
        self.over, self._ending = threading.Event(), threading.Lock()
        self._leash, self._heard, self._work = _Leash(), 0, 0.0
        self._active = self.begun  # when it last printed or computed something
        number, name = tempfile.mkstemp(prefix="luk-run-")
        self._file = Path(name)
        try:
            with os.fdopen(number, "wb") as out:
                self.process = subprocess.Popen(command, cwd=folder, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW, env=env)
        except OSError:
            self._leash.close()
            self._file.unlink(missing_ok=True)
            raise
        self._leash.hold(self.process)
        try:
            self.process.stdin.write(text.encode())
            self.process.stdin.close()
        except OSError:
            pass  # it ended without reading

    def _used(self) -> _Used:
        used = _Used()
        self._leash._api.QueryInformationJobObject(ctypes.c_void_p(self._leash._job), 1, ctypes.byref(used), ctypes.sizeof(used), None)
        return used

    @property
    def children(self) -> int:
        """Programs that it started and that still run."""
        with self._ending:
            return 0 if self.over.is_set() else self._used().active

    @property
    def seconds(self) -> float:
        return time.monotonic() - self.begun

    @property
    def busy(self) -> bool:
        """False for a server that only waits for visitors."""
        return not self.over.is_set() and time.monotonic() - self._active < 60

    def output(self, tail: int = 0) -> str:
        """All of it, or only about the last so many bytes."""
        if self.over.is_set():
            return self._last[-tail:]
        try:
            with open(self._file, "rb") as file:
                file.seek(max(0, file.seek(0, 2) - tail) if tail else 0)
                return file.read().decode("utf-8", "replace").strip()
        except OSError:
            return ""

    def progress(self) -> tuple[str, float]:
        """("210 of 1350", seconds left), as far as the last lines tell."""
        last = self.output(3000)
        steps = [(int(a), int(b)) for a, b in _STEP.findall(last) if int(b) >= 10 and 0 < int(a) <= int(b)]
        if steps:
            done, all_of = steps[-1]
            return f"{done}/{all_of}", self.seconds * (all_of - done) / done
        parts = [float(p) for p in _PART.findall(last) if 0 < float(p) <= 100]
        return (f"{parts[-1]:.0f} %", self.seconds * (100 - parts[-1]) / parts[-1]) if parts else ("", 0.0)

    def wait(self, seconds: float, stop: threading.Event) -> bool:
        """True when the program itself has ended."""
        until = time.monotonic() + seconds
        while self.process.poll() is None and time.monotonic() < until and not stop.is_set():
            time.sleep(0.1)
        return self.process.poll() is not None

    def keep(self, stop: threading.Event, seconds: float) -> None:
        """Let it go on in the background, with an end in sight."""
        threading.Thread(target=self._watch, args=(stop, self.begun + seconds), name="long run", daemon=True).start()

    def _watch(self, stop: threading.Event, until: float) -> None:
        looked = 0.0
        while self.children:
            now = time.monotonic()
            if stop.is_set():
                return self.end("The user stopped it.")
            if now > until:
                return self.end(f"It was still running after {clock(self.seconds)} and was ended.")
            if now - looked >= LOOK:
                with self._ending:
                    if self.over.is_set():
                        return None
                    looked, used = now, self._used()
                size, work = self._file.stat().st_size if self._file.exists() else 0, (used.user + used.kernel) / 1e7
                if size > MOST_OUTPUT:
                    return self.end("It wrote far too much output and was ended.")
                if size != self._heard or work - self._work > LOOK * 0.1:
                    self._active = now
                self._heard, self._work = size, work
            time.sleep(0.2)
        return self.end()

    def end(self, why: str = "") -> None:
        """End it with everything it started. Harmless when it is over already."""
        with self._ending:
            if self.over.is_set():
                return
            self.why = why
            self._leash.end()
            self.process.wait(10)
            self.code, self.took = self.process.returncode, self.seconds
            self._last = self.output()
            self.over.set()
            self._leash.close()
        try:
            self._file.unlink()
        except OSError:
            pass

    def verdict(self) -> str:
        return self.why or f"Exit code {self.code}."


class Runs:
    """The long runs of one job."""

    def __init__(self, stop: threading.Event, called: Callable[[], bool], show: Callable[[Run], None]):
        """called: whether the user has written something, so that a wait ends early. show puts the progress in front of the user."""
        self._stop, self._called, self._show = stop, called, show
        self.all: dict[int, Run] = {}

    @property
    def live(self) -> dict[int, Run]:
        return {n: r for n, r in self.all.items() if not r.over.is_set()}

    @property
    def busy(self) -> bool:
        return any(r.busy for r in self.live.values())

    def take(self, run: Run, seconds: float) -> int:
        """The number of a run that goes on from now, or 0 if too many do."""
        if len(self.live) >= AT_ONCE:
            return 0
        number = len(self.all) + 1
        self.all[number] = run
        run.keep(self._stop, seconds)
        self._show(run)
        log.info("coworker: %s goes on in the background", run.title[:120])
        return number

    def pick(self, number: int = 0) -> tuple[int, Run] | None:
        number = number or max(self.live or self.all, default=0)
        return (number, self.all[number]) if number in self.all else None

    def wait(self, number: int, run: Run, seconds: float) -> None:
        until, shown = time.monotonic() + seconds, 0.0
        while not run.over.wait(0.2) and time.monotonic() < until and not self._stop.is_set() and not self._called():
            if time.monotonic() - shown > 2:
                shown = time.monotonic()
                self._show(run)
        self._show(run)

    def end(self) -> None:
        for run in self.live.values():
            run.end("It was ended with the job.")
