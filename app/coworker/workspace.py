"""What the coworker may do in one project folder: read, search, write, and run a few fixed kinds of checks.

Only run_command takes a command line from the model, after the check in safeguard.py. For the rest it names a file, and LUK builds the command. Every file is
copied before it is changed. Deleting, installing and running things that reach outside the project ask the user first.
"""
import base64
import ctypes
import fnmatch
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from app.coworker import lookup
from app.coworker.safeguard import acts, classify, git_runs, grave, sends
from app.coworker.runs import LONGEST, Run, Runs, clock
from app.memory.store import FOLDER, ROOT, Store
from app.security.outside import Question, asked_for
from app.tools.coder import problem

log = logging.getLogger("luk")
OWN = ".luk"  # LUK's notes and copies inside the project
_SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", ".idea", ".vs", "dist", "build", "Library", "Temp", "obj", ".pytest_cache", OWN}
_SECRET = re.compile(r"(?:^|[\\/])(?:\.env(?:\..+)?|.*\.(?:pem|key|pfx|p12)|id_[rd]sa.*|credentials.*|secrets?\..*)$", re.I)
_LONG = 9000  # characters of one result, so that a file does not fill the model's memory
SECONDS = 90  # after this a run goes on in the background
WAIT = 600  # the longest wait for it at a time
_STARTERS = {".git", ".vscode", ".idea", ".github", ".claude", ".cursor", ".husky"}  # files here start by themselves, or instruct other programs
# A page may fetch fonts and libraries from these, and nothing else. A page that carries words out is the oldest trick
_SHELVES = "fonts.googleapis.com;fonts.gstatic.com;cdn.jsdelivr.net;cdnjs.cloudflare.com;unpkg.com"
_STARTS = re.compile(r"\b(?:Start-Process|saps|start)\b", re.I)
_SCRIPT = re.compile(r"\s*(?:cd\s+[\w./\\ -]+;\s*)*python(?:\.exe)?\s+[\w./\\-]+\.py\b[^|;&<>$\n]*", re.I)  # run_python does this without a question each time
_QUIET = re.compile(r"\s*(?:mkdir\b|echo\b|pwd\b|cd\b|cls\b|git\s+(?:init|add|commit|status)\b)[^|;&\n]*", re.I)  # commands that show nothing of others


SHOWS = "what a command shows"


class Refused(Exception):
    """The message goes back to the model."""


def _cut(text: str, most: int = _LONG) -> str:
    return text if len(text) <= most else f"{text[: most * 2 // 3]}\n[... {len(text) - most} characters left out ...]\n{text[-most // 3 :]}"


class _SHFILEOP(ctypes.Structure):
    from ctypes import wintypes as _wt
    _fields_ = [("hwnd", _wt.HWND), ("wFunc", _wt.UINT), ("pFrom", _wt.LPCWSTR), ("pTo", _wt.LPCWSTR),
                ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", _wt.BOOL), ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", _wt.LPCWSTR)]


def recycle(path: Path) -> bool:
    """Send a file to the Recycle Bin, so a delete can always be undone. False if Windows would not."""
    flags = 0x40 | 0x10 | 0x4 | 0x400  # allow undo, no confirm dialog, silent, no error UI
    op = _SHFILEOP(None, 3, str(path.resolve()) + "\x00\x00", None, flags, False, None, None)
    try:
        return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not path.exists()
    except Exception:
        return False


class Workspace:
    def __init__(self, root: Path, ask: Callable[[str], bool], stop: threading.Event, confirm: Callable[[str], bool] | None = None,
                 said: Callable[[], str] = lambda: "", kept: Store | None = None, called: Callable[[], bool] = lambda: False, show: Callable[[Run], None] = lambda run: None,
                 free: Callable[[], bool] = lambda: False):
        """ask puts a yes-or-no question to the user; confirm does the same but is never waved through by full access.
        free says whether the user has given this project Full+ access.
        said gives the user's own words, and kept remembers which files Mark wrote itself."""
        self.root, self._ask, self._stop = root.resolve(), ask, stop
        self.runs = Runs(stop, called, show)
        self._confirm = confirm or ask
        self.free, self._strange = free, ""  # where text of strangers came from. What a command shows is not counted here, unlike below
        self._said, self._made = said, kept or Store("mark_made", {})
        self._seen = ""  # where text came from that neither the user nor Mark wrote
        self.built: set[str] = set()
        self._hinted = False
        self._may_run = False  # one yes covers the runs of one job
        self._approved: set[str] = set()  # sources with a second look that the user allowed
        self.changed: list[str] = []
        self.pictures: list[str] = []  # base64 PNG that the last tool wants to show
        self.points = None  # keeps each file as it was before a message of the user
        self._copies = self.root / OWN / "before" / time.strftime("%Y-%m-%d_%H%M%S")

    # Files

    def _path(self, name: str, there: bool = False) -> Path:
        path = (self.root / name.strip().strip('"')).resolve()
        if not path.is_relative_to(self.root):
            raise Refused("That is outside the project folder. Only files inside it can be used." + (" If the user asked for something there, use run_command." if self.free() else ""))
        if OWN in path.relative_to(self.root).parts:
            raise Refused("That folder holds LUK's own notes. Leave it alone.")
        if _SECRET.search(str(path)):
            raise Refused("That file may hold passwords or keys, so it stays closed. Ask the user for what you need from it.")
        if there and not path.is_file():
            raise Refused(f"There is no file {name}.")
        return path

    def _name(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    # What comes from others

    def _own(self, path: Path) -> bool:
        """Whether the file is exactly as Mark wrote it."""
        mark = self._made.value.get(str(self.root), {}).get(self._name(path))
        return bool(mark) and mark == hashlib.sha256(path.read_bytes()).hexdigest()

    def saw(self, source: str) -> None:
        self._seen = self._seen or source
        if source != SHOWS:
            self._strange = self._strange or source

    @property
    def outside(self) -> str:
        """The first thing here that is not Mark's own work, or ''. From then on Mark may be misled, and full access does not cover risky steps."""
        if not self._seen:
            for path in self._all():
                try:
                    if not self._own(path):
                        self._seen = self._name(path)
                        break
                except OSError:
                    continue
        return self._seen

    @property
    def wary(self) -> str:
        """As outside. With Full+ access only text of strangers counts: files that Mark did not write, the internet, packages, places outside the project."""
        if not self.free():
            return self.outside
        if not self._strange:
            try:
                self._strange = next((self._name(p) for p in self._all() if not self._own(p)), "")
            except OSError:
                return "files that cannot be read"
        return self._strange

    def _careful(self, question: str, mild: bool = False) -> bool:
        """For steps that could carry something out of the project or bring something in. mild: Full+ access covers it in any case."""
        if (source := self.wary) and not (mild and self.free()):
            return self._confirm((question if isinstance(question, Question) else Question(question)).because(source))
        return self._ask(question)

    def _hidden(self, text: str) -> str:
        """Passwords and keys of the project never reach the model, whatever command shows them."""
        for path in self._secrets():
            for value in re.findall(r"[=:]\s*[\"']?([^\s\"',]{6,})", path.read_text(encoding="utf-8", errors="replace")[:20000]):
                text = text.replace(value, "[hidden: from a file with passwords]")
        return text

    def _secrets(self) -> list[Path]:
        return [p for p in self._all() if _SECRET.search(str(p)) and p.stat().st_size < 100_000][:20]

    def _all(self):
        for folder, folders, names in os.walk(self.root):
            folders[:] = sorted(f for f in folders if f not in _SKIP)
            for name in sorted(names):
                yield Path(folder) / name

    def list_files(self, pattern: str = "*") -> str:
        found = [f"{self._name(p)} ({p.stat().st_size} bytes)" for p in self._all() if fnmatch.fnmatch(self._name(p), pattern) or fnmatch.fnmatch(p.name, pattern)]
        return "The project has no such files yet." if not found else "\n".join(found[:200]) + (f"\n... and {len(found) - 200} more" if len(found) > 200 else "")

    @staticmethod
    def _text(path: Path) -> str:
        data = path.read_bytes()
        if b"\0" in data[:4000]:
            raise Refused("That is not a text file.")
        return data.decode("utf-8-sig", "replace").replace("\r\n", "\n")

    def read_file(self, path: str, first_line: int = 1, lines: int = 250) -> str:
        target = self._path(path, True)
        try:
            text = {".pdf": lookup.pdf, ".ipynb": lookup.notebook, ".docx": lookup.office, ".xlsx": lookup.office, ".pptx": lookup.office}.get(target.suffix.lower(), self._text)(target).split("\n")
        except (ValueError, AttributeError) as error:
            raise Refused(f"That file cannot be read: {error}") from error
        first = max(1, int(first_line))
        part = text[first - 1 : first - 1 + max(1, min(int(lines), 400))]
        more = f"\n[{len(text)} lines in all]" if len(part) < len(text) else ""
        return _cut("\n".join(f"{n}\t{line}" for n, line in enumerate(part, first))) + more

    def search(self, words: str, pattern: str = "*") -> str:
        try:
            wanted = re.compile(words, re.I)
        except re.error:
            wanted = re.compile(re.escape(words), re.I)
        hits, until = [], time.monotonic() + 15
        for path in self._all():
            if time.monotonic() > until or len(hits) >= 80:
                break
            if not (fnmatch.fnmatch(self._name(path), pattern) or fnmatch.fnmatch(path.name, pattern)) or path.stat().st_size > 1_000_000 or _SECRET.search(str(path)):
                continue
            try:
                text = self._text(path)
            except (Refused, OSError):
                continue
            hits += [f"{self._name(path)}:{n}: {line.strip()[:200]}" for n, line in enumerate(text.split("\n"), 1) if wanted.search(line)][:20]
        return "\n".join(hits[:80]) or "Nothing found."

    def _keep(self, path: Path) -> None:
        """Copy a file as it was before this job, once."""
        if self.points is not None:
            self.points.keep(path, self._made.value.get(str(self.root), {}).get(self._name(path)))
        copy = self._copies / path.relative_to(self.root)
        if path.exists() and not copy.exists():
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)

    def _save(self, path: Path, text: str, own: bool) -> str:
        """own: Mark wrote it all, before it had read anything of others."""
        starter = next((p for p in path.relative_to(self.root).parts if p.lower() in _STARTERS), None)
        if starter == ".git":
            raise Refused("Git keeps its own files there. Use git commands.")
        if starter and not (self._ask if self.free() and not self.wary else self._confirm)(Question(f"Mark wants to write {self._name(path)}. Programs start or obey such files by themselves. Shall it?", text)):
            raise Refused("The user does not want that file.")
        ending = "\r\n" if path.exists() and b"\r\n" in path.read_bytes()[:4000] else "\n"
        self._keep(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline=ending)
        name = self._name(path)
        if own:
            made = self._made.value
            self._made.set({**made, str(self.root): {**made.get(str(self.root), {}), name: hashlib.sha256(path.read_bytes()).hexdigest()}})
        if name not in self.changed:
            self.changed.append(name)
        fault = problem(text, path.suffix[1:]) if path.suffix in (".py", ".html") else None
        return f"\nWarning: {fault}" if fault else ""

    def write_file(self, path: str, content: str) -> str:
        target = self._path(path)
        new = not target.exists()
        fault = self._save(target, content, not self.wary)
        return f"{'Created' if new else 'Replaced'} {self._name(target)}, {len(content.splitlines())} lines.{fault}"

    def edit_file(self, path: str, old: str, new: str) -> str:
        target = self._path(path, True)
        text = self._text(target)
        if not old or (times := text.count(old)) == 0:
            raise Refused("The old text is not in the file. Read the file again and copy the lines exactly, without the line numbers.")
        if times > 1:
            raise Refused(f"The old text is there {times} times. Take in more of the lines around it.")
        fault = self._save(target, text.replace(old, new), not self.wary)
        return f"Changed {self._name(target)}.{fault}"

    def delete_file(self, path: str) -> str:
        target = self._path(path, True)
        if not self._ask(f"Shall I delete {self._name(target)} from {self.root.name}?"):
            raise Refused("The user does not want that file deleted.")
        self._keep(target)
        if not recycle(target):  # the Recycle Bin is the user's safety net; fall back to a plain delete, the kept copy still remains
            target.unlink()
        return f"Deleted {self._name(target)}. It is in the Recycle Bin, and a copy is kept."

    # Runs

    @property
    def _python(self) -> str:
        own = self.root / ".venv" / "Scripts" / "python.exe"
        return str(own if own.exists() else Path(sys.executable).with_name("python.exe"))

    def _allow(self, sources: list[Path]) -> None:
        """One yes for the job, and another for each source that does more than work on its own data."""
        if not self._may_run:
            if not self._ask(f"May I run the programs and tests that I write in {self.root.name}, for as long as this job lasts?"):
                raise Refused("The user does not want programs to be run. Finish the work without running it, and say that it is untested.")
            self._may_run = True
        own, found = {p.stem for p in sources} | {p.name for p in self.root.iterdir() if p.is_dir()}, {}
        for source in sources:
            text = self._text(source)
            for what, where in acts(self._name(source), text, own).items():
                found.setdefault(what, []).append(where)
            if re.search(r"os\.(?:remove|unlink|rmdir)|rmtree|\.unlink\(|\.rmdir\(", text):
                found.setdefault("deletes files", []).append("")
        if any("network" in what for what in found):
            self.saw("what the program fetches")
        mark = json.dumps(found, sort_keys=True)  # another file or another address is a new question
        if found and mark not in self._approved:
            told = " and ".join(f"{what} ({'; '.join(where[:5])})" if any(where) else what for what, where in sorted(found.items()))
            mild = set(found) <= {"deletes files", "reaches files outside the project", "uses parts that I do not know as harmless"}
            if self.free() and {"deletes files", "reaches files outside the project"} <= set(found):
                ask = self._confirm  # it could delete anything on this PC, and that has no way back
            else:
                ask = self._ask if set(found) == {"deletes files"} else lambda q: self._careful(q, mild)
            if not ask(f"The code in {self.root.name} {told}. Shall I run it anyway?"):
                raise Refused("The user does not allow this run. Change the code so that it does not need that, or finish without running it.")
            self._approved.add(mark)

    def _sources(self, ending: str) -> list[Path]:
        found = [p for p in self._all() if p.suffix.lower() in (ending, ending + "w")]
        if (len(found) > 200 or any(p.stat().st_size > 400_000 for p in found)) and "size" not in self._approved:
            if not self._careful(f"{self.root.name} has more code than I can check. Shall I run it anyway?"):
                raise Refused("The user does not allow this run. Finish without running it, and say that it is untested.")
            self._approved.add("size")
        return [p for p in found if p.stat().st_size <= 400_000][:200]

    def _script(self, what: str) -> None:
        """Programs that are not Python cannot be read beforehand, so the user sees what would start."""
        try:
            scripts = json.loads((self.root / "package.json").read_text(encoding="utf-8")).get("scripts") or {}
        except (OSError, ValueError, AttributeError):
            scripts = {}
        told = "\n".join(f"{k}: {v}" for k, v in scripts.items() if re.search(rf"\b(?:pre|post)?{re.escape(k.removeprefix('pre').removeprefix('post'))}\b", what)) if scripts else ""
        mark = what + told
        if mark not in self._approved:
            if not self._careful(Question(f"May I run this in {self.root.name}?", what + (f"\n\nwhich starts\n{told}" if told else ""))):
                raise Refused("The user does not want that to be run.")
            self._approved.add(mark)

    def _run(self, command: list[str], text: str = "", seconds: float = SECONDS, most: float = 0) -> str:
        """most: a run that is not over after the seconds goes on in the background, for so long at most."""
        env = {k: v for k, v in os.environ.items() if not re.search(r"^QT_|KEY|TOKEN|SECRET|PASSWORD", k, re.I)}
        if (own := self.root / ".venv" / "Scripts").is_dir():  # "python" in a command is the same one that install_package fills
            env = {k: f"{own}{os.pathsep}{v}" if k.upper() == "PATH" else v for k, v in env.items()}
        run = Run(command[-1], command, self.root, {**env, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}, text)
        over = run.wait(seconds, self._stop)
        started = over and most and bool(_STARTS.search(command[-1])) and run.children  # Start-Process: the command is over, its program is not
        if (not over or started) and most and not self._stop.is_set() and (number := self.runs.take(run, most)):
            what = "The command is over, but the program it started" if started else f"It takes longer than {seconds:.0f} seconds, so it"
            return f"Run {number}. {what} goes on in the background and is not lost. Use wait_for_run, and do not start it again.\n{self._state(run)}"
        run.end("" if over else f"It was still running after {seconds:.0f} seconds and was ended.")
        return f"{run.verdict()}\n{_cut(self._hidden(run.output()), 6000) or '(no output)'}"

    def _state(self, run: Run) -> str:
        step, left = run.progress()
        said = _cut(self._hidden(run.output(8000)), 1500)
        return f"{clock(run.seconds)} so far" + (f", {step}, about {clock(left)} left" if step else "") + f".\nLast output:\n{said or '(none yet)'}"

    def wait_for_run(self, number: int = 0, seconds: int = WAIT) -> str:
        if not (found := self.runs.pick(int(number))):
            raise Refused("There is no such run in the background.")
        number, run = found
        self.runs.wait(number, run, max(5, min(int(seconds), WAIT)))
        if run.over.is_set():
            return f"{run.verdict()} Run {number} is over after {clock(run.took)}.\n{_cut(self._hidden(run.output()), 6000) or '(no output)'}"
        return f"Run {number} goes on. {self._state(run)}"

    def stop_run(self, number: int = 0) -> str:
        if not (found := self.runs.pick(int(number))):
            raise Refused("There is no such run in the background.")
        found[1].end("You ended it.")
        return f"Run {found[0]} is ended."

    def run_python(self, path: str, arguments: str = "", typed_input: str = "", seconds: int = 30) -> str:
        target = self._path(path, True)
        if target.suffix != ".py":
            raise Refused("Only .py files can be run this way.")
        self._allow(self._sources(".py"))
        seconds = max(3, min(int(seconds), LONGEST))
        return self._run([self._python, str(target), *arguments.split()], typed_input, min(seconds, SECONDS), seconds if seconds > SECONDS else 0)

    def run_tests(self) -> str:
        """Python tests, or those that package.json names."""
        if list(self.root.glob("**/test*.py")) or list(self.root.glob("**/*_test.py")):
            self._allow(self._sources(".py"))
            has = subprocess.run([self._python, "-c", "import pytest"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0
            return self._run([self._python, "-m", *(["pytest", "-q", "-x", "--no-header", "-p", "no:cacheprovider"] if has else ["unittest", "discover", "-v"])])
        if (self.root / "package.json").exists() and (npm := shutil.which("npm.cmd")):
            self._script("npm test")
            return self._run([npm, "test", "--silent"])
        raise Refused("There are no tests yet. Python tests go into files named test_*.py.")

    def run_command(self, command: str) -> str:
        """Run a PowerShell command in the project. A fixed safety check decides: safe runs, unusual is shown to the user, dangerous is refused."""
        verdict, why = classify(command, self.root)
        if verdict in ("safe", "project") and re.search(r"\bgit\b", command, re.I) and (self.root / ".git").exists() and git_runs(self.root):
            verdict, why = "ask", "uses Git settings of this project that can start a program"
        if verdict == "refuse":
            raise Refused(f"That command is refused for safety: it {why}. Do it a safer way, or ask the user to run it themselves.")
        if verdict == "ask" and _SCRIPT.fullmatch(command) and not self._hinted:
            self._hinted = True  # once: if it has a reason for the command, the user decides
            raise Refused("Use run_python for that file. Then the user is not asked for each run, and a long one can go on in the background. It starts in the project folder.")
        if verdict == "ask":
            danger = (grave(command, bool(self.wary), (ROOT, FOLDER)) or ("Git" in why and self.wary and why)) if self.free() else why
            if not (self._confirm if danger else self._ask)(Question(f"Mark wants to run a command in {self.root.name}.", command, danger or why, self.wary)):
                raise Refused("The user did not allow that command. Try another way.")
        elif verdict == "project":
            self._allow(self._sources(".py"))
            if not re.fullmatch(r"\s*pytest\b[^|;&\n]*", command):
                self._script(command)
        elif verdict == "install" and not self._bring(re.sub(r"^\s*\w+\s+\w+", "", command), Question(f"May I run this in {self.root.name}? It {why}.", command)):
            raise Refused("The user does not want it installed. Use what is there.")
        said = self._run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], most=LONGEST)
        if not _QUIET.fullmatch(command):
            self.saw("the internet" if sends(command) else "a place outside the project" if "outside" in why else SHOWS)
        log.info("coworker command (%s): %s -> %s", verdict, command[:200], said.split("\n", 1)[0])
        return said

    def _bring(self, names: str, question: str) -> bool:
        """Packages run code of strangers. Those that the user named need no second question with full access."""
        return self._ask(question) if asked_for(names, self._said()) else self._careful(question)

    def install_package(self, name: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][\w.-]*(?:==[\w.]+)?", name):
            raise Refused("Name one package from PyPI, such as pygame.")
        if not self._bring(name, f"Shall I install {name} from the internet for {self.root.name}? It stays inside the project."):
            raise Refused("The user does not want it installed. Use what is there.")
        if not (self.root / ".venv").exists():
            self._run([str(Path(getattr(sys, "_base_executable", sys.executable)).with_name("python.exe")), "-m", "venv", str(self.root / ".venv")], seconds=180)
        self.saw("a package from the internet")
        return self._run([self._python, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary", ":all:", name], seconds=400)

    def build_exe(self, path: str, name: str = "") -> str:
        """One .exe in the project folder that opens with a double click, with the project's pictures and other data inside."""
        target = self._path(path, True)
        if target.suffix != ".py":
            raise Refused("Name the .py file that starts the program.")
        name = re.sub(r"[^\w -]", "", name.removesuffix(".exe")).strip()[:40] or (target.stem if target.stem != "main" else self.root.name)
        self._allow(self._sources(".py"))
        # A project with packages of its own needs them inside the .exe. All others share one PyInstaller
        place = self.root / ".venv" if (self.root / ".venv").exists() else FOLDER / "exe-tools"
        python = place / "Scripts" / "python.exe"
        if not list(place.glob("Lib/site-packages/PyInstaller")):
            if not self._ask("To make an .exe I need PyInstaller from the internet. Shall I install it?"):
                raise Refused("The user does not want PyInstaller installed. Say how to start the .py file instead.")
            if not python.exists():
                self._run([str(Path(getattr(sys, "_base_executable", sys.executable)).with_name("python.exe")), "-m", "venv", str(place)], seconds=180)
            said = self._run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "--only-binary", ":all:", "pyinstaller"], seconds=400)
            if not said.startswith("Exit code 0"):
                return said
        code = "\n".join(self._text(p) for p in self._sources(".py"))
        window = bool(re.search(r"^\s*(?:import|from) (?:tkinter|pygame|PySide6|PyQt\d|customtkinter|arcade|wx|kivy|pyglet)\b", code, re.M))
        data = [p for p in self._all() if p.suffix.lower() not in (".py", ".pyc", ".exe", ".md", ".spec", ".log", ".toml") and not p.name.startswith(".") and not _SECRET.search(str(p)) and p.name != "requirements.txt"][:300]
        exe = self.root / f"{name}.exe"
        self._keep(exe)
        exe.unlink(missing_ok=True)  # an old one must not pass for the new one
        work = self.root / OWN / "build"
        said = self._run([str(python), "-m", "PyInstaller", "--onefile", "--noconfirm", "--log-level", "WARN", "--windowed" if window else "--console", "--name", name, "--distpath", str(self.root),
                          "--workpath", str(work), "--specpath", str(work), *(f"--add-data={p};{p.parent.relative_to(target.parent) if p.is_relative_to(target.parent) else '.'}" for p in data), str(target)], seconds=400)
        shutil.rmtree(work, ignore_errors=True)
        if not exe.exists():
            return f"Error: no .exe was made.\n{said}"
        self.built.add(exe.name)
        trial = self._run([str(exe)], seconds=12)
        fine = "Traceback (most recent" not in trial and (trial.startswith("It was still running") or trial.startswith("Exit code 0"))
        return (f"Made {exe.name}, {exe.stat().st_size / 2**20:.0f} MB. " + ("It starts. " if fine else "But it ends with an error. ") + f"A trial of 12 seconds: {trial}"
                + ("\nInside the .exe, find data files next to the code with Path(__file__).parent, and save the user's data next to sys.executable." if data or not fine else ""))

    def look_at_picture(self, path: str) -> str:
        """Show a picture of the project to the model, small enough for its memory."""
        from PySide6.QtCore import QBuffer, Qt
        from PySide6.QtGui import QImage, QImageReader

        target = self._path(path, True)
        if target.suffix.lower() not in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"):
            raise Refused("That is not a picture. For a video, save a few of its frames as one .png first and look at that.")
        reader = QImageReader(str(target))
        size = reader.size()
        if size.isValid() and size.width() * size.height() > 60_000_000:
            raise Refused("That picture is too large. Save a smaller copy and look at that.")
        image = reader.read()
        if image.isNull():
            raise Refused("That file cannot be opened as a picture. It may be broken.")
        about = f"{image.width()} x {image.height()} pixels."
        tiny = image.scaled(32, 32).convertToFormat(QImage.Format.Format_Grayscale8)
        light = [tiny.pixelColor(x, y).red() for x in range(32) for y in range(32)]
        if max(light) - min(light) < 8:
            about += f" Almost all of it is one plain {'white' if min(light) > 240 else 'black' if max(light) < 16 else 'colour'}, so something may be wrong."
        if max(image.width(), image.height()) > 1280:
            image = image.scaled(1280, 1280, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        buffer = QBuffer()
        buffer.open(QBuffer.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        self.pictures.append(base64.b64encode(bytes(buffer.data())).decode())
        return about + "\nThe picture follows."

    def look_at_page(self, path: str) -> str:
        """Open a page of the project in an invisible browser: its errors and a picture."""
        target = self._path(path, True)
        if target.suffix not in (".html", ".htm"):
            raise Refused("Only .html files can be looked at this way.")
        self._allow([])
        edge = next((p for p in (Path(os.environ.get(v, "")) / "Microsoft/Edge/Application/msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles")) if p.exists()), None)
        if not edge:
            raise Refused("There is no browser for this.")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            picture = Path(folder) / "page.png"
            said = self._run([str(edge), "--headless=new", "--disable-gpu", "--mute-audio", "--no-first-run",
                              "--proxy-server=http://127.0.0.1:9", f"--proxy-bypass-list={_SHELVES};<-loopback>", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", f"--user-data-dir={folder}\\profile", "--window-size=1100,750",
                              "--virtual-time-budget=4000", "--enable-logging=stderr", "--v=0", f"--screenshot={picture}", target.as_uri()], seconds=40)
            faults = re.findall(r'CONSOLE[^\]]*\]\s*(".*?), source: .*?\((\d+)\)', said)
            if picture.exists():
                self.pictures.append(base64.b64encode(picture.read_bytes()).decode())
        return ("Messages in the browser's console:\n" + "\n".join(f"line {line}: {text}" for text, line in faults[:20]) if faults else "No errors in the browser's console.") + (
            "\nThe picture of the page follows." if self.pictures else "\nThere is no picture.")
