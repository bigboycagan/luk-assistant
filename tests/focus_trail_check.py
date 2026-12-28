"""Does Focus find its way back in a real browser, and does it notice a button that does nothing? Its own Edge with its own pages, real clicks.
It takes the mouse for half a minute, so run it while nobody uses the PC, with LUK closed: .venv/Scripts/python.exe tests/focus_trail_check.py"""
import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace as S

os.environ["LUK_DATA"] = folder = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
from app.configuration.settings import Settings  # noqa: E402
from app.focus.agent import FocusAgent  # noqa: E402
from app.focus.finder import windows  # noqa: E402
from app.tools import router  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
STYLE = "<style>body{font:20px sans-serif}button,a{display:block;margin:30px;padding:16px;width:220px}.glow:hover{background:#06c;color:#fff}</style>"
hits = []


class Pages(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        name = self.path.strip("/") or "home"
        hits.append(name)
        if name == "slow":
            time.sleep(1.0)
        body = (f"<title>{name.title()} page</title>{STYLE}<h1>{name.title()}</h1><button>Dead one</button><button class=glow>Glowing one</button>"
                "<button onclick=\"document.body.append('It is done. '.repeat(20))\">Live one</button><a href=/inner>Inner link</a><a href=/slow>Slow link</a>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    log_message = lambda self, *a: None  # noqa: E731


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://shop.example:{server.server_port}"
start = [EDGE, f"--user-data-dir={folder}/edge", "--no-first-run", "--no-default-browser-check", "--mute-audio", "--host-resolver-rules=MAP * 127.0.0.1", "--force-renderer-accessibility", "--window-size=1200,900"]
browser = subprocess.Popen([*start, f"{base}/home"])
box = Toolbox(Settings(), S(volume=1), None)
box.tools["open_website"].run = lambda url: subprocess.Popen([*start, url]) and "Opening the page."
page = lambda: next((t for h, t, _ in windows() if h == box.screen._front_handle()), "")  # noqa: E731
engine = S(tools=box, _words=router, _several=lambda t: None, _local=lambda line: line, replying=False)
lines = []
agent = FocusAgent(S(settings=Settings(), engine=engine, loading=[], type=lambda t: None, llm=S(away=False, next_line=lambda m, stop=None: lines.pop(0) if lines else "say: Done.")), lambda: None)
good = bad = 0


def say(words, title="", line="", never="", thought=""):
    global good, bad
    box.screen.eyes.watch(20)
    time.sleep(1.2)
    lines[:] = [thought] if thought else []
    begun = time.monotonic()
    agent.hear(words)
    while agent.state in ("working", "loading") and time.monotonic() - begun < 15:
        time.sleep(0.01)
    if agent.state == "asking":
        agent.answer(True)
        while agent.state in ("working", "asking") and time.monotonic() - begun < 15:
            time.sleep(0.01)
    took = time.monotonic() - begun
    time.sleep(1.5)
    ok = title.lower() in page().lower() and line.lower() in agent.line.lower() and not (never and never.lower() in agent.line.lower())
    good, bad = good + ok, bad + (not ok)
    print(f"{'ok   ' if ok else 'WRONG'} {took:4.1f} s  {words}: {agent.line} | {page()[:50]}", flush=True)


try:
    time.sleep(6)
    if "Home page" not in page():
        sys.exit(f"The browser is not in front, so nothing was tried: {page()[:40]}")
    for name in ("lamps", "soup", "coffee"):
        say(f"open the {name} for me please would you", f"{name} page", thought=f"open_website: {base}/{name}")
    count = len(hits)
    say("go back two steps", "lamps page")
    say("go back to the previous page", "coffee page")
    print("     pages loaded again:", len([h for h in hits[count:] if "ico" not in h]))
    say("click dead one", "coffee", "no change")
    say("did it work", "coffee", "no")
    say("click glowing one", "coffee", "no change")  # it only lights up
    say("click live one", "coffee", "clicked", never="no change")
    say("click slow link", "slow page", never="no change")
    say("did that work", "slow page", "yes")
    say("go back", "coffee page")
    say("click inner link", "inner page")
    say("where am i", line="inner page")
    print(good, "right,", bad, "wrong")
finally:
    subprocess.run(["taskkill", "/PID", str(browser.pid), "/T", "/F"], capture_output=True)
    server.shutdown()
sys.stdout.flush()
os._exit(0)
