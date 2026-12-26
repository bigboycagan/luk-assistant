"""Real YouTube, Spotify and research pages in the default browser. Plays a few seconds of music and closes its tabs again.

Usage: python tests/media_check.py [seconds to wait until nobody uses the PC]
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-media-")
sys.path.insert(0, str(Path(__file__).parents[1]))
import uiautomation as ua  # noqa: E402

from app.assistant.watch import idle_seconds  # noqa: E402
from app.configuration.settings import load  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
box = Toolbox(load(), SimpleNamespace(stop_music=lambda: None, music_ahead=0))
limit = time.time() + float((sys.argv + ["0"])[1])
while idle_seconds() < 15 and time.time() < limit:
    time.sleep(1)


def do(name, **arguments):
    """In a thread of its own, as LUK does it."""
    out = []
    started = time.perf_counter()
    worker = threading.Thread(target=lambda: out.append(box.call(name, arguments)))
    worker.start()
    worker.join()
    print(f"{name} {arguments}: {out[0]}  ({time.perf_counter() - started:.1f} s)")


def close_tab(*titles):
    with ua.UIAutomationInitializerInThread():
        window = ua.GetForegroundControl().GetTopLevelControl()
        title = window.Name + " ".join(c.Name for c, _ in ua.WalkControl(window, maxDepth=12) if c.ControlTypeName == "DocumentControl")
    if any(t.lower() in title.lower() for t in titles):
        do("press_key", key="close tab")
        time.sleep(1)
    else:
        print("left open, another window is in front:", title)


print("before:", box.media.now_playing())
do("play_online", song="Back in Black", service="youtube")
for _ in range(12):
    time.sleep(1)
    if box.media.now_playing():
        break
print("Windows says it plays:", box.media.now_playing())
time.sleep(3)
do("control_media", action="pause")
time.sleep(1)
print("after the pause:", box.media.now_playing())
do("control_media", action="play")
time.sleep(1.5)
print("after play:", box.media.now_playing())
close_tab("youtube")
do("play_online", song="Back in Black", service="spotify")
print("Windows says it plays:", box.media.now_playing())
close_tab("spotify")
