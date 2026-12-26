"""Workshop mode for real: a console on the screen, two broken scripts, the real screen reader. Silent.

Waits until nobody has touched the PC for 20 seconds. Usage: python tests/workshop_check.py [seconds to wait at most]"""
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-workshop-")
sys.path.insert(0, str(Path(__file__).parents[1]))
import uiautomation as ua  # noqa: E402

from app.assistant.watch import idle_seconds  # noqa: E402
from app.configuration.settings import load  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.INFO, format="    %(message)s", stream=sys.stdout)
until = time.time() + float((sys.argv + ["40"])[1])
while idle_seconds() < 20:
    if time.time() > until:
        raise SystemExit("someone is using the PC, not tested")
    time.sleep(1)
folder = Path(tempfile.mkdtemp(prefix="luk-demo-"))
(folder / "scores.py").write_text("values = []\nprint('average')\nprint(sum(values) / len(values))\n")
(folder / "greet.py").write_text("def greet(name)\n    print(name)\n")
(folder / "go.bat").write_text(f'@echo off\ntitle LUK demo\necho working\nping -n 13 127.0.0.1 >nul\n"{sys.executable}" scores.py\nping -n 16 127.0.0.1 >nul\n"{sys.executable}" greet.py\nping -n 40 127.0.0.1 >nul\nexit\n')
box = Toolbox(load(), SimpleNamespace(stop_music=lambda: None, music_ahead=0))
told = []
box.announce = lambda line: told.append((time.time(), line() if callable(line) else line))
console = subprocess.Popen(["cmd", "/c", str(folder / "go.bat")], cwd=folder, creationflags=subprocess.CREATE_NEW_CONSOLE)
try:
    window = ua.WindowControl(searchDepth=1, SubName="LUK demo")
    if not window.Exists(10):
        raise SystemExit("the console did not open")
    window.SetActive()
    started = time.time()
    print(box.call("workshop", {"state": "on"}))
    while len(told) < 2 and time.time() < started + 50:
        time.sleep(0.5)
    for at, line in told:
        print(f"{at - started:.0f} s: {line}")
    print(box.call("workshop", {"state": "off"}))
finally:
    subprocess.run(["taskkill", "/PID", str(console.pid), "/T", "/F"], capture_output=True)
