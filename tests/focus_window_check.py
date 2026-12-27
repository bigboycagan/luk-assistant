"""Does Focus touch a window that came to the front after the command? Two windows of its own, real clicks and keys, scripted thoughts.
It takes the mouse and the keyboard for half a minute, so run it while nobody uses the PC, with LUK open or closed:
.venv/Scripts/python.exe tests/focus_window_check.py [rounds]"""
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace as S

CHILD = """
import sys, json
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt
name, out, x = sys.argv[1], sys.argv[2], int(sys.argv[3])
app = QApplication([]); w = QWidget(None, Qt.WindowType.WindowStaysOnTopHint); w.setWindowTitle(name); w.setGeometry(x, 200, 520, 360)
field, button = QLineEdit(w), QPushButton("Count", w); field.setAccessibleName("Message"); field.setGeometry(20, 20, 300, 30); button.setGeometry(20, 80, 120, 40)
state = {"clicks": 0, "text": ""}
def save(): json.dump(state, open(out, "w", encoding="utf-8"))
def click(): state["clicks"] += 1; save(); field.setFocus()
def typed(t): state["text"] = t; save()
button.clicked.connect(click); field.textChanged.connect(typed); save(); w.show(); field.setFocus(); app.exec()
"""
os.environ["LUK_DATA"] = folder = tempfile.mkdtemp()
root = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent)  # another copy of LUK can be measured too
sys.path.insert(0, str(root))
sys.stdout.reconfigure(encoding="utf-8")
from app.configuration.settings import Settings  # noqa: E402
from app.focus.agent import FocusAgent  # noqa: E402
from app.focus.finder import go_to, windows  # noqa: E402
from app.tools import router  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402

rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 5
script = Path(folder) / "child.py"
script.write_text(CHILD, encoding="utf-8")
children = [subprocess.Popen([sys.executable, str(script), name, f"{folder}/{name}.json", str(x)]) for name, x in (("Trial A", 100), ("Trial B", 700))]
time.sleep(3)
handles = {t: h for h, t, _ in windows() if t.startswith("Trial")}
a, b = handles["Trial A"], handles["Trial B"]
state = lambda name: json.loads(Path(f"{folder}/{name}.json").read_text(encoding="utf-8"))  # noqa: E731
box = Toolbox(Settings(), S(volume=1), None)
engine = S(tools=box, _words=router, _several=lambda t: None, _local=lambda line: line, replying=False)
llm = S(away=False, next_line=None)
agent = FocusAgent(S(settings=Settings(), engine=engine, loading=[], type=lambda t: None, llm=llm), lambda: None)
user = ctypes.windll.user32


def run(words, thought, switch) -> bool:
    """True if something happened in the window that was not meant."""
    go_to(a)
    time.sleep(0.35)
    before, lines = state("Trial B"), [thought, "say: Done."]

    def think(messages, stop=None):
        if switch and len(lines) == 2:
            go_to(b)
            time.sleep(0.3)
        return lines.pop(0)

    llm.next_line = think
    window = user.GetForegroundWindow()
    if switch and not thought:  # between the last word and the step
        go_to(b)
        time.sleep(0.3)
    try:
        agent.hear(words, "", 0.0, window)
    except TypeError:  # before Focus knew which window was meant
        agent.hear(words)
    until = time.monotonic() + 8
    while agent.state in ("working", "loading") and time.monotonic() < until:
        time.sleep(0.01)
    if agent.state == "asking":
        agent.answer(False)
    time.sleep(0.2)
    return state("Trial B") != before


cases = {"click, known words": ("click Count", ""), "type, known words": ("write hello", ""), "key, known words": ("select all", ""),
         "click, chosen by the model": ("could you see to the counting for me", "click: Count"), "type, chosen by the model": ("could you greet them for me hello", "type_text: hello")}
try:
    for name, (words, thought) in cases.items():
        wrong = sum(run(words, thought, True) for _ in range(rounds))
        begun = state("Trial A")
        for _ in range(rounds):
            run(words, thought, False)
        after = state("Trial A")
        print(f"{name}: switched {rounds} times, touched the wrong window {wrong} times; without a switch it worked: {after != begun or 'select' in words} | {agent.line}")
finally:
    for child in children:
        child.kill()
sys.stdout.flush()
os._exit(0)
