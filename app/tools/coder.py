"""Small programs that Qwen writes, kept in their own folder. Running a script always needs a yes."""
import ast
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path

from app.tools.base import ToolError

log = logging.getLogger("luk")
_RUNNER = Path(__file__).with_name("_run_program.py")
_BROWSER_WORK = re.compile(r"\b(oyun\w*|site\w*|web\w*|sayfa\w*|games?|websites?|web ?pages?|pages?|sites?|animation|landing|portfolio|clock|drawing|visual)\b", re.I)
_RULES = """You write one complete, working program in a single file. Reply with one code block and nothing else.
Write at most 180 lines. No placeholders, no TODO, no missing parts. Use English names and short comments."""
_KIND = {
    "html": "Write one HTML file with its CSS and JavaScript inside it. Use no external files, libraries or network. "
            "Make it look polished: dark background, one accent color, good spacing. Games start with a click or a key and show how to play.",
    "py": "Write Python 3.12. Use only the standard library. Windows and forms use tkinter. Console programs explain themselves with input() "
          "prompts. Never delete or overwrite the user's files.",
}
_WORRY = {
    "changes or deletes files": r"os\.(remove|unlink|rmdir|rename|replace)|shutil\.|\.unlink\(|\.rmdir\(|\.write_|open\([^)]*['\"][wax]b?\+?['\"]",
    "starts other programs": r"subprocess|os\.system|os\.popen|startfile|ctypes|winreg|exec\(|eval\(|__import__",
    "uses the network": r"socket|urllib|http\.|requests|smtplib|ftplib",
}


def slug(text: str) -> str:
    text = re.sub(r"^(?:please )?(?:(?:write|make|create|build|code|program)(?: me)? )?(?:(?:a|an|the|some|simple|small|little|python|html|program|script|that|which|to) )*",
                  "", text.lower().strip())
    return "-".join(re.findall(r"[a-z0-9]+", text)[:5]) or "program"


def worries(source: str) -> list[str]:
    return [what for what, pattern in _WORRY.items() if re.search(pattern, source)]


def problem(source: str, kind: str) -> str | None:
    """What is plainly wrong with the code, or None."""
    if kind == "py":
        try:
            ast.parse(source)
        except SyntaxError as error:
            return f"Syntax error in line {error.lineno}: {error.msg}"
        return None
    low = source.lower()
    if "</html>" not in low:
        return "The file ends before </html>. Write a shorter version."
    if low.count("<script") != low.count("</script>"):
        return "A script tag is not closed."
    return None


class Coder:
    def __init__(self, write: Callable[[str, str], str], folder: str):
        """write(rules, request) is a long answer from Qwen."""
        self._write, self.folder = write, Path(folder).expanduser()
        self.last: Path | None = None

    def _generate(self, request: str, kind: str) -> str:
        source = self._code(self._write(_RULES + "\n" + _KIND[kind], request))
        if fault := problem(source, kind):
            log.info("first version of the program: %s", fault)
            source = self._code(self._write(_RULES + "\n" + _KIND[kind], f"{request}\n\nYour first version had this problem: {fault}\nWrite the whole file again."))
            if fault := problem(source, kind):
                raise ToolError("I wrote it twice, but it still has an error, so I haven't saved it. Try asking for something simpler.")
        return source

    @staticmethod
    def _code(reply: str) -> str:
        blocks = re.findall(r"```[\w+-]*\n(.*?)(?:```|\Z)", reply, re.S)
        return (max(blocks, key=len) if blocks else reply).strip() + "\n"

    def write_program(self, task: str) -> str:
        kind = "html" if _BROWSER_WORK.search(task) and not re.search(r"\bpython\b", task, re.I) else "py"
        source = self._generate(f"Write this program: {task}", kind)
        name, number = slug(task), 2
        folder = self.folder / name
        while folder.exists():  # never overwrite an earlier program
            folder, number = self.folder / f"{name}-{number}", number + 1
        folder.mkdir(parents=True)
        self.last = folder / ("index.html" if kind == "html" else "main.py")
        self.last.write_text(source, encoding="utf-8")
        return self._show("It's written")

    def _show(self, start: str) -> str:
        if code := shutil.which("code"):
            subprocess.Popen(["cmd", "/c", code, str(self.last.parent), str(self.last)], creationflags=subprocess.CREATE_NO_WINDOW)
        lines = len(self.last.read_text(encoding="utf-8").splitlines())
        if self.last.suffix == ".html":
            webbrowser.open(self.last.as_uri())
            return f"{start}, sir: {lines} lines, open in your browser."
        return f"{start}, sir: {lines} lines."

    def _latest(self) -> Path:
        if not (self.last and self.last.exists()):
            files = [*self.folder.glob("*/main.py"), *self.folder.glob("*/index.html")]
            if not files:
                raise ToolError("I have not written a program yet.")
            self.last = max(files, key=lambda f: f.stat().st_mtime)
        return self.last

    def change_program(self, change: str) -> str:
        path = self._latest()
        old = path.read_text(encoding="utf-8")
        source = self._generate(f"Here is a program:\n```\n{old}```\nChange it as follows, and keep the rest as it is: {change}", path.suffix[1:])
        path.with_name(f"{path.stem}.{time.strftime('%H%M%S')}.old{path.suffix}").write_text(old, encoding="utf-8")
        path.write_text(source, encoding="utf-8")
        return self._show("I've changed it")

    def run_question(self) -> str | None:
        path = self._latest()
        if path.suffix == ".html":
            return None
        found = worries(path.read_text(encoding="utf-8"))
        return (f"Be careful: this program {' and '.join(found)}. " if found else "") + "Shall I run it?"

    def run_program(self) -> str:
        path = self._latest()
        if path.suffix == ".html":
            webbrowser.open(path.as_uri())
            return "It's open in your browser."
        errors = path.with_name("error.txt")
        errors.unlink(missing_ok=True)
        # Only a program that talks in text gets a console. One with its own window runs without
        windowed = bool(re.search(r"\b(?:tkinter|pygame|PySide6|PyQt\d)\b", path.read_text(encoding="utf-8"))) and "input(" not in path.read_text(encoding="utf-8")
        python = Path(sys.executable).with_name("pythonw.exe" if windowed else "python.exe")
        subprocess.Popen([str(python), str(_RUNNER), str(path)], cwd=path.parent, creationflags=0 if windowed else subprocess.CREATE_NEW_CONSOLE,
                         env={k: v for k, v in os.environ.items() if not k.startswith("QT_")})
        for _ in range(12):  # most mistakes show at once
            time.sleep(0.25)
            if errors.exists():
                fault = errors.read_text(encoding="utf-8").strip().splitlines()[-1]
                return f"It stopped with an error: {fault[:120]}. Tell me to fix it, and I'll try."
        return "It's running."

    def fix_program(self) -> str:
        errors = self._latest().with_name("error.txt")
        if not errors.exists():
            raise ToolError("I have no error from that program. Tell me what should change.")
        return self.change_program("Fix this error:\n" + errors.read_text(encoding="utf-8")[-1200:])
