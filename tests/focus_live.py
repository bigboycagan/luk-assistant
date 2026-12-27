"""Focus in the LUK that runs: opens it with its shortcut, types, closes it, and measures from outside. It starts nothing and makes no sound.
Run while nobody uses the keyboard: .venv/Scripts/python.exe tests/focus_live.py"""
import ctypes
import statistics
import sys
import time
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.focus.finder import windows  # noqa: E402

user = ctypes.windll.user32
user.FindWindowW.restype = ctypes.c_void_p
KEYS = {"alt": 0x12, "ctrl": 0x11, "space": 0x20, "esc": 0x1B, "enter": 0x0D}


def bar_keys() -> None:
    """Twice opens the bar to type in. Once would listen."""
    press("alt", "space")
    time.sleep(0.1)
    press("alt", "space")


def press(*keys) -> None:
    codes = [KEYS.get(k) or ord(k.upper()) for k in keys]
    for code in codes:
        user.keybd_event(code, 0, 0, 0)
    for code in reversed(codes):
        user.keybd_event(code, 0, 2, 0)


def until(true, limit=2.0) -> float:
    begun = time.perf_counter()
    while not true() and time.perf_counter() - begun < limit:
        time.sleep(0.0005)
    return 1000 * (time.perf_counter() - begun)


window = user.FindWindowW(None, "Focus")
if not window:
    sys.exit("Focus is not there. Is LUK running?")
window = ctypes.c_void_p(window)
owner = ctypes.c_ulong()
user.GetWindowThreadProcessId(window, ctypes.byref(owner))
luk = psutil.Process(owner.value)
opens, focused, closes = [], [], []
luk.cpu_percent()
time.sleep(3)
print(f"at rest: {luk.cpu_percent():.1f} % of one core, {luk.memory_info().rss / 2**20:.0f} MB for all of LUK")
for _ in range(10):
    begun = time.perf_counter()
    bar_keys()
    until(lambda: user.IsWindowVisible(window))
    opens.append(1000 * (time.perf_counter() - begun))
    until(lambda: user.GetForegroundWindow() == window.value)
    focused.append(1000 * (time.perf_counter() - begun))
    time.sleep(0.5)
    begun = time.perf_counter()
    press("esc")
    until(lambda: not user.IsWindowVisible(window))
    closes.append(1000 * (time.perf_counter() - begun))
    time.sleep(0.25)
# A whole errand: the calculator comes and goes again, with the keyboard only
def calculators() -> int:
    return sum("calculator" in w[1].lower() for w in windows())


if "--errand" in sys.argv and not calculators():
    bar_keys()
    time.sleep(0.25)
    for letter in "calculator":
        press(letter)
    begun = time.perf_counter()
    press("enter")
    until(calculators, 8)
    print(f"Enter until the calculator runs: {1000 * (time.perf_counter() - begun):.0f} ms")
    time.sleep(2)
    bar_keys()
    time.sleep(0.25)
    for letter in "close calculator":
        press("space" if letter == " " else letter)
    press("enter")
    until(lambda: not calculators(), 8)
    print("and it is closed again" if not calculators() else "but it is still open")
for name, times in (("on the screen", opens), ("takes the keyboard", focused), ("gone again", closes)):
    print(f"{name}: {statistics.median(times):.0f} ms, at worst {max(times):.0f}")
