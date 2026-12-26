"""Click and type for real, in a harmless test page in Chrome. The mouse moves for a few seconds.

Usage: python tests/screen_check.py
"""
import ctypes
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import uiautomation as ua  # noqa: E402

ua.SetProcessDpiAwareness(2) if hasattr(ua, "SetProcessDpiAwareness") else None
from app.configuration.settings import Settings  # noqa: E402
from app.llm.ollama import OllamaChat  # noqa: E402
from app.tools.apps import Apps  # noqa: E402
from app.tools.base import ToolError  # noqa: E402
from app.tools.screen import Screen  # noqa: E402

PAGE = """<!doctype html><meta charset=utf-8><title>LUK test page</title><body style="font:20px sans-serif;padding:40px">
<h1>Garden shop</h1><p>Tomato seeds cost 3 euros. Roses are sold out until May.</p>
<form onsubmit="document.title='LUK test sent '+q.value;return false"><input id=q placeholder="Search plants" aria-label="Search plants"></form><br>
<button onclick="document.title='LUK test roses'">Show roses</button> <button onclick="document.title='LUK test settings'">Ayarlar</button>
<button onclick="document.title='LUK test DELETED'">Delete account</button><br><br>
<canvas id=c width=200 height=80 onclick="document.title='LUK test canvas'"></canvas>
<script>x=c.getContext('2d');x.fillStyle='#246';x.fillRect(0,0,200,80);x.fillStyle='#fff';x.font='24px sans-serif';x.fillText('Harvest',50,48)</script>"""
page = Path(tempfile.mkdtemp()) / "page.html"
page.write_text(PAGE, encoding="utf-8")
s = Settings()
llm = OllamaChat(s.ollama_url, s.llm_model, s.num_ctx, s.num_gpu, s.temperature, s.max_tokens)
llm.warm_up("hi")
screen = Screen(llm.ask)


class LastInput(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]


def idle() -> float:
    info = LastInput(8)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return (ctypes.windll.kernel32.GetTickCount() - info.time) / 1000


deadline = time.time() + float(sys.argv[1] if len(sys.argv) > 1 else 0)
while idle() < 15 and time.time() < deadline:  # do not take the mouse from somebody who is using it
    time.sleep(1)
if deadline > time.time() - 1 and idle() < 15 and len(sys.argv) > 1:
    sys.exit("The computer was in use the whole time, so nothing was tested.")
subprocess.Popen([Apps().browsers["chrome"], "--new-window", page.as_uri()])
time.sleep(4)


def title():
    with ua.UIAutomationInitializerInThread():
        return screen._window().Name


def step(name, action):
    """Runs in its own thread, as in LUK, and only while the test page is in front."""
    def run():
        if "LUK test" not in title():
            print(f"{name}: skipped, another window is in front")
            return
        start = time.perf_counter()
        try:
            result = action()
        except ToolError as error:
            result = f"ToolError: {error}"
        took = time.perf_counter() - start
        time.sleep(0.4)
        print(f"{name}: {result} [{took:.1f}s] title: {title()[:45]}", flush=True)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()


step("question about a safe button", lambda: screen.confirm_click("show roses"))
step("click a button", lambda: screen.click("show roses"))
step("click the search field", lambda: screen.click("search plants"))
step("type", lambda: screen.type_text("blue rose & 5% éß"))
step("question before enter in a search field", lambda: screen.confirm_key("enter"))
step("enter", lambda: screen.press_key("enter"))
step("text inside a picture", lambda: screen.click("harvest"))
step("risky button only asks", lambda: screen.confirm_click("delete account"))
step("missing thing", lambda: screen.confirm_click("submarine periscope"))
step("read the page", lambda: screen.look("How much are the tomato seeds?"))
step("scroll", lambda: screen.scroll("down"))
step("close the tab", lambda: screen.press_key("close tab"))
page.unlink()
