"""'Check this out' for real: a broken script in a console and in VS Code, the real screen reader and the real Qwen.

Usage: python tests/check_this.py [seconds to wait until nobody uses the PC]
"""
import ctypes
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-check-")
sys.path.insert(0, str(Path(__file__).parents[1]))
import uiautomation as ua  # noqa: E402

from app.assistant.watch import idle_seconds  # noqa: E402
from app.configuration.settings import load  # noqa: E402
from app.llm.ollama import OllamaChat  # noqa: E402
from app.tools.files import Entry, squash  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402

logging.basicConfig(level=logging.INFO, format="    %(message)s", stream=sys.stdout)
logging.getLogger("httpx").setLevel(logging.WARNING)
sys.stdout.reconfigure(encoding="utf-8")
patience = (sys.argv + ["0"])[1]
folder = Path(tempfile.mkdtemp(prefix="luk-demo-"))
CRASH = """import statistics

scores = {"Ada": [80, 95, 70], "Can": [], "Ece": [60, 88]}


def average(values):
    return sum(values) / len(values)


for name, values in scores.items():
    print(name, round(average(values), 1))
"""
TYPO = """def greet(name)
    print("Hello " + name)


greet("Ada")
"""
s = load()
llm = OllamaChat(s.ollama_url, s.llm_model, s.num_ctx, s.num_gpu, s.temperature, s.max_tokens)
llm.warm_up("Hi")
box = Toolbox(s, SimpleNamespace(stop_music=lambda: None, music_ahead=0), llm)
box.files._ready.wait(60)
limit = time.time() + float(patience)
while idle_seconds() < 15 and time.time() < limit:
    time.sleep(1)


def front(title):
    for _ in range(40):
        window = ua.WindowControl(searchDepth=1, SubName=title)
        if window.Exists(0.2):
            window.SetActive()
            time.sleep(1.5)
            return window
    raise SystemExit(f"no window {title}")


def check(path):
    if os.environ.get("SHOW"):
        print(repr(box.screen.read_text()))
    started = time.perf_counter()
    answer = box.call("check_this", {})
    print(f"  {time.perf_counter() - started:.1f} s: {answer}")
    if pending := box.gate.take():
        started = time.perf_counter()
        said = []
        box.announce = said.append
        print("  after yes:", pending.action())
        while not said:
            time.sleep(0.1)
        print(f"  {time.perf_counter() - started:.1f} s: {said[0]()}")
        run = subprocess.run([sys.executable, str(path)], capture_output=True, text=True)
        print("  the script now ends with", run.returncode, repr(run.stdout[-120:]), run.stderr[-200:])


print("console with a traceback")
crash = folder / "scores.py"
crash.write_text(CRASH, encoding="utf-8")
console = subprocess.Popen(["cmd", "/k", f"title luk-demo-console & {Path(sys.executable)} {crash}"], creationflags=subprocess.CREATE_NEW_CONSOLE)
try:
    front("luk-demo-console")
    check(crash)
finally:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(console.pid)], capture_output=True)

if os.environ.get("SHOW"):
    raise SystemExit
print("VS Code with a syntax error, not run yet")
typo = folder / "luk_demo_greeting.py"
typo.write_text(TYPO, encoding="utf-8")
box.files._entries.append(Entry(str(typo), squash(typo.name), False, 1, time.time()))
subprocess.run([shutil.which("code"), "-n", str(typo)], creationflags=subprocess.CREATE_NO_WINDOW)
window = front("luk_demo_greeting.py")
try:
    time.sleep(3)
    check(typo)
finally:
    ctypes.windll.user32.PostMessageW(ctypes.c_void_p(window.NativeWindowHandle), 0x10, 0, 0)
