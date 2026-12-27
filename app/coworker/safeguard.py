"""A fixed-rule safety check for the commands Mark asks to run. No model judgement: plain patterns decide.

"safe" only reads and runs at once. "project" and "install" need the same yes as LUK's own tools for that, which Full access
gives. "ask" is always shown to the user first, and "refuse" never runs. In any doubt the answer is "ask".
Only Full+ access lets an "ask" pass, and even then not what grave() names.
"""
import ast
import re
import sys
from pathlib import Path

# Split a command line into the separate commands inside it, so a dangerous one cannot hide after a safe one.
_SPLIT = re.compile(r"\s*(?:\|\||&&|\||;|&|\n)\s*")

# Clearly destructive or system-level: never run, whatever else is on the line.
_REFUSE = [
    (r"\bformat\b\s+[a-z]:", "formats a drive"),
    (r"\bdiskpart\b", "edits disk partitions"),
    (r"\b(shutdown|Restart-Computer|Stop-Computer|logoff)\b", "shuts down or restarts the computer"),
    (r"\bcipher\b.*\s/w", "wipes free disk space"),
    (r"\bvssadmin\b.*\bdelete\b", "deletes system restore points"),
    (r"\bbcdedit\b", "changes Windows boot settings"),
    (r"Set-MpPreference\b.*-Disable", "turns off the virus protection"),
    (r"\bnetsh\b.*advfirewall.*\boff\b", "turns off the firewall"),
    (r"(reg(\.exe)?\s+(add|delete)|Set-ItemProperty|New-ItemProperty|Remove-ItemProperty)\b.*\bHK(LM|EY_LOCAL)", "changes protected Windows registry settings"),
    (r"(Start-Process|runas)\b.*(-Verb\s+RunAs|/user:)", "asks for administrator rights"),
    (r"(Invoke-Expression|\biex\b|\|\s*iex)\b.*(http|DownloadString|New-Object\s+Net)", "downloads code from the internet and runs it"),
    (r"(curl|wget|Invoke-WebRequest|iwr)\b.*\|\s*(iex|bash|sh|powershell|pwsh)", "downloads something and runs it at once"),
    (r"DownloadString\s*\(", "downloads code from the internet and runs it"),
    (r":\(\)\s*\{\s*:\s*\|\s*:", "is a fork bomb"),
]

# A recursive delete aimed at a drive root, the home folder or a Windows folder: refuse whatever order the parts come in.
_WIPE = re.compile(r"\b(rm|del|erase|Remove-Item|rd|rmdir)\b", re.I)
_RECURSE = re.compile(r"(\s-[a-z]*r[a-z]*\b|\s/s\b|-Recurse)", re.I)
_ROOT = re.compile(r"(^|[\s=\"'])(/\s*$|/\*|[A-Za-z]:\\?(\s|$|\*)|~|\$HOME|\$env:USERPROFILE|%USERPROFILE%|%SystemRoot%|%SystemDrive%|[A-Za-z]:\\Windows|[A-Za-z]:\\Users(\\|\s|$))", re.I)


def _wipes_root(text: str) -> bool:
    return bool(_WIPE.search(text) and _RECURSE.search(text) and (_ROOT.search(text) or _ROOT.search(text.replace("/", "\\"))))  # Windows takes both slashes

# Signs that need the user's eyes first.
_SUSPECT = [
    (r"\b(rm|del|erase|Remove-Item|rd|rmdir|Clear-Content)\b", "deletes files"),
    (r"\b(mv|move|Move-Item|rename|ren|Rename-Item)\b", "moves or renames files"),
    (r"(Invoke-WebRequest|iwr|curl|wget|Start-BitsTransfer|Invoke-RestMethod)\b", "downloads from or sends to the internet"),
    (r"\bgit\b.*\bpush\b", "sends code to a remote repository"),
    (r"\bgit\b.*\bclean\b.*-[a-z]*f", "deletes untracked files"),
    (r"(schtasks|Register-ScheduledTask|sc(\.exe)?\s+(create|delete|config)|setx|\[Environment\]::SetEnvironmentVariable)\b", "changes Windows or scheduled-task settings"),
    (r"(taskkill|Stop-Process|kill)\b", "ends another program"),
    (r"(\.env\b|id_[rd]sa|\.pem\b|\.pfx\b|credentials|secret|password|\bAPI[_-]?KEY)", "touches secrets"),
    (r"\bsudo\b|-Verb\s+RunAs|runas\b", "asks for higher rights"),
    (r"(^|[\s=])(/|[A-Za-z]:\\)", "reaches a path outside the project"),
    (r"\.\.[\\/]", "steps outside the project with .."),
    (r"\bpython\b\s+-c|\bnode\b\s+-e|\bpowershell\b.*-EncodedCommand", "runs code given on the command line"),
    (r">\s*[A-Za-z]:\\|>\s*/", "writes to a file outside the project"),
]

# Commands that only read or make an empty folder. Nothing else runs without a question.
_READS = {"dir", "ls", "type", "cat", "echo", "pwd", "cd", "mkdir", "get-childitem", "gci", "get-content", "select-string",
          "test-path", "where.exe", "whoami", "hostname", "ver", "tree", "findstr", "cls", "clear",
          "get-process", "get-date", "start-sleep", "sleep", "select-object", "select", "sort-object", "measure-object", "format-table", "format-list"}
_GIT = {"status", "diff", "log", "show", "add", "commit", "init", "blame", "ls-files", "rev-parse"}
# These run code of the project itself, so they need the same yes as run_python and run_tests
_RUNNERS = {"pytest": None, "dotnet": {"build", "test"}, "cargo": {"build", "test", "check"}, "go": {"build", "test", "vet"},
            "npm": {"test", "t", "run", "run-script", "build"}, "pnpm": {"test", "run", "build"}, "yarn": {"test", "run", "build"}}
_LISTS = {"npm": {"ls", "list", "outdated"}, "pnpm": {"list", "outdated"}, "yarn": {"list", "outdated"}, "pip": {"list", "show", "freeze", "check"}}
_INSTALLS = {"npm": {"install", "i", "ci"}, "pnpm": {"install", "i", "add"}, "yarn": {"install", "add"}}
_PACKAGE = re.compile(r"(@[\w.-]+/)?[A-Za-z0-9][\w.-]*(@[\w.^~-]+)?|-D|--save-dev", re.I)
_ELSEWHERE = re.compile(r"(^|[\s=,\"'])(~|/|\\\\|[A-Za-z][\w.]*:[\\/\w])|(^|[\s=,\"'\\/])\.\.($|[\s\\/\"'])")  # home, a root, a share, any drive (env: and HKCU: too), or a folder up
_QUOTED = re.compile(r"'[^']*'|\"[^\"$`]*\"")  # words in quotes, as long as PowerShell would not work anything out inside them


def _plain(segment: str) -> bool:
    """No brackets, variables, redirections or odd quotes: PowerShell can hide a whole second command in any of them."""
    bare = _QUOTED.sub(" ", segment)
    return segment.isprintable() and not re.search(r"[(){}\[\]$`@<>\"'%#\u2018-\u201f]|::", bare)


def _segment_verdict(segment: str) -> tuple[str, str]:
    for pattern, why in _SUSPECT:
        if re.search(pattern, segment, re.I):
            return "ask", why
    if not _plain(segment):
        return "ask", "has brackets, variables or a redirection, which can hide another command"
    words = segment.lower().split()
    first, rest = words[0], words[1:]
    sub = rest[0] if rest else ""
    message = first == "git" and sub == "commit"  # what a commit says is only text
    if _ELSEWHERE.search(_QUOTED.sub(" ", segment) if message else segment):
        return "ask", "reaches a place outside the project"
    if first in _READS:
        return "safe", ""
    if first == "git" and sub in _GIT and not re.search(r"\s--?(output|ext-diff|textconv|exec|template|separate-git-dir|no-index)", segment, re.I):
        return "safe", ""
    if sub in _LISTS.get(first, ()):
        return "safe", ""
    if first in _RUNNERS and (_RUNNERS[first] is None or sub in _RUNNERS[first]):
        return "project", "runs code of this project"
    if sub in _INSTALLS.get(first, ()) and all(_PACKAGE.fullmatch(w) for w in rest[1:]):
        return "install", "installs packages from the internet into the project"
    return "ask", "is not on the list of known safe commands"


def classify(command: str, root: Path | None = None) -> tuple[str, str]:
    """Return ("safe"|"project"|"install"|"ask"|"refuse", reason). The worst verdict among the parts of the line wins; dangerous lines are refused whole."""
    command = (command or "").strip()
    if not command:
        return "refuse", "there is no command"
    for pattern, why in _REFUSE:  # checked on the whole line, so a pipe into iex cannot be split apart
        if re.search(pattern, command, re.I):
            return "refuse", why
    if _wipes_root(command):
        return "refuse", "force-deletes a drive, home or Windows folder"
    order = {"safe": 0, "project": 1, "install": 2, "ask": 3, "refuse": 4}
    worst, reason = "safe", ""
    for segment in _SPLIT.split(command):
        if not segment.strip():
            continue
        verdict, why = _segment_verdict(segment)
        if order[verdict] > order[worst]:
            worst, reason = verdict, why
    return worst, reason


# With Full+ access these work on files of this PC only. After Mark has read foreign text, any other command is shown first
_LOCAL = _READS | {"move-item", "copy-item", "new-item", "rename-item", "remove-item", "move", "copy", "ren", "del", "rm", "mv", "cp", "start-process", "python", "py", "ffmpeg", "ffprobe", "magick", "node", "tar",
                   "expand-archive", "compress-archive", "get-filehash", "out-null", "where-object", "stop-process"}
_DELETES = re.compile(r"\b(?:rm|del|erase|ri|rd|rmdir|Remove-Item|Clear-\w+)\b|\bDelete\(", re.I)
_WEB = re.compile(r"\w+://|\bwww\.", re.I)
_TALKS = [re.compile(pattern, re.I) for pattern, why in _SUSPECT if "internet" in why or "remote" in why]
_PRIVATE = [re.compile(pattern, re.I) for pattern, why in _SUSPECT if "secrets" in why]


def sends(command: str) -> bool:
    """Whether the command talks to the network, as far as its words show."""
    return bool(_WEB.search(command)) or any(t.search(command) for t in _TALKS)


def _in_sight(segment: str) -> bool:
    """A plain local command, with nothing worked out inside it and no code on the line."""
    words = segment.lower().split()
    if words[0] in ("python", "py", "node") and (len(words) < 2 or words[1].startswith("-")):
        return False
    return _plain(segment) and (words[0] in _LOCAL or _segment_verdict(segment)[0] in ("safe", "project"))


def grave(command: str, strangers: bool, own: tuple[Path, ...] = ()) -> str:
    """Why the user is asked even with Full+ access, or "". strangers: Mark has read text that neither it nor the user wrote. own: LUK's folders."""
    flat = command.replace("/", "\\").lower()
    if any(str(p).lower() in flat or len(p.name) > 4 and p.name.lower() + "\\" in flat for p in own):
        return "reaches LUK's own files"
    if _DELETES.search(command) and (_ELSEWHERE.search(command) or re.search(r"[$({`]|::", _QUOTED.sub(" ", command))):
        return "deletes files that may be outside the project, and they do not go to the Recycle Bin"
    if strangers:
        if sends(command):
            return "downloads from or sends to the internet"
        if any(t.search(command) for t in _PRIVATE):
            return "touches secrets"
        if not all(_in_sight(part) for part in _SPLIT.split(command) if part.strip()):
            return "is not on the list of known safe commands"
    return ""


# What a Python file may import without a word to the user. Anything else is named in the question.
_HARMLESS = set("""__future__ abc argparse array ast bisect calendar cmath collections colorsys contextlib copy csv dataclasses datetime decimal difflib enum
fractions functools gc getpass glob graphlib hashlib heapq html inspect io itertools json keyword locale logging math numbers operator os pathlib pprint queue
random re sched secrets shutil sqlite3 statistics string struct sys tempfile textwrap threading time timeit tkinter token tokenize traceback turtle types typing
unicodedata unittest uuid warnings wave weakref winsound zlib zoneinfo pytest pygame numpy PIL matplotlib pandas PySide6 customtkinter arcade pyglet colorama rich""".split())
_ACTS = [
    ("starts other programs", r"subprocess|os\.(?:system|popen|exec\w+|spawn\w+)|startfile|ctypes|winreg|multiprocessing|pty\b|win32|pyautogui|keyboard|pynput"),
    ("uses the network", r"\bsocket|urllib|\bhttp\.|httpx|aiohttp|requests|smtplib|ftplib|telnetlib|websocket|webbrowser|xmlrpc|asyncio\.open_connection"),
    ("runs code that cannot be read beforehand", r"\b(?:exec|eval|compile|__import__)\s*\(|importlib|runpy|marshal|pickle|__builtins__|__subclasses__|__globals__|b64decode|fromhex|getattr\(\s*(?:os|sys|shutil)\b"),
    ("reaches files outside the project", r"(?<![\w/])[A-Za-z]:(?:\\\\|/)\w|expanduser|Path\.home|USERPROFILE|APPDATA|HOMEPATH|(?:\.\.[\\/]+){2}|[\"']\\\\\\\\\w"),
]
_HOST = re.compile(r"\b(?:https?|wss?|ftp)://([\w.-]+)|[\"']((?:[\w-]+\.)+(?:com|net|org|io|dev|app|ru|cn|xyz|me|tr|info|site|online|top|test))[\"'/:]", re.I)


def acts(name: str, source: str, own: set[str]) -> dict[str, str]:
    """What a Python file does beyond working on its own data: {what: where}. own are the project's modules."""
    found = {}
    for what, pattern in _ACTS:
        if re.search(pattern, source):
            hosts = sorted({a or b for a, b in _HOST.findall(source)}) if what == "uses the network" else []
            found[what] = name + (f", for {', '.join(hosts[:6])}" if hosts else "")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return found
    loads = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and not n.level}
    strange = sorted({m.split(".")[0] for m in loads} - _HARMLESS - own)
    if strange and not found:
        known = [m for m in strange if m in sys.stdlib_module_names]
        found["uses parts that I do not know as harmless"] = f"{name}: {', '.join([*known, *(m for m in strange if m not in known)][:6])}"
    return found


# Keys of a Git configuration that name a program. A downloaded project can bring its own
_GIT_RUNS = re.compile(r"^\s*(?:fsmonitor|hookspath|sshcommand|external|textconv|clean|smudge|process|pager|editor|askpass|command|helper|program|driver|path|url|cmd)\s*=|^\s*\[(?:include|alias|filter|diff\s|credential)", re.I | re.M)


def git_runs(root: Path) -> bool:
    """Whether a plain "git status" or "git commit" here could start a program."""
    git = root / ".git"
    try:
        if git.is_file():
            return True  # its settings are elsewhere
        config = "".join((git / n).read_text(encoding="utf-8", errors="replace") for n in ("config", "config.worktree") if (git / n).exists())
        config = re.sub(r"(?im)^\s*url\s*=\s*(?:https://|git@)\S+\s*$", "", config)
        return bool(_GIT_RUNS.search(config)) or any(p.is_file() and p.suffix != ".sample" for p in (git / "hooks").glob("*"))
    except OSError:
        return True
