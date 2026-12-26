"""The parts that simulations fake, on the real computer: launching, volume, music and the microphone.

Usage: python tests/real_check.py
Opens Calculator and closes it again, and puts the volume back. The microphone recording is not saved.
"""
import sys
import time
from pathlib import Path

import numpy as np
import psutil
import soundfile as sf

sys.path.insert(0, str(Path(__file__).parents[1]))
from app.audio.clap import ClapDetector  # noqa: E402
from app.audio.devices import EchoCanceller, Microphone, Speaker  # noqa: E402
from app.configuration.settings import Settings  # noqa: E402
from app.tools import system  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402

OUT = Path(__file__).parent / "output"
speaker = Speaker(EchoCanceller(), volume=0.05)
t0 = time.perf_counter()
box = Toolbox(Settings(), speaker)
print(f"toolbox ready in {time.perf_counter() - t0:.1f}s")
box.files._ready.wait(60)
print(f"file index: {len(box.files._entries)} names in {box.files._scanned - time.monotonic() + time.perf_counter() - t0:.1f}s")


def calculators():
    return {p.pid for p in psutil.process_iter(["name"]) if "calculator" in (p.info["name"] or "").lower()}


before = calculators()
print(box.call("open_app", {"application_name": "calculator"}))
time.sleep(5)
new = calculators() - before
print("Calculator started:", bool(new) if not before else f"was already open, new processes: {len(new)}")
for pid in new:
    psutil.Process(pid).terminate()

endpoint = system._endpoint()
level, muted = endpoint.GetMasterVolumeLevelScalar(), endpoint.GetMute()
print(f"volume was {level:.2f}, muted {muted}")
try:
    print(box.call("change_volume", {"level": "12"}), "->", round(endpoint.GetMasterVolumeLevelScalar(), 2), "muted", endpoint.GetMute())
finally:
    endpoint.SetMasterVolumeLevelScalar(level, None)
    endpoint.SetMute(muted, None)
print(f"volume restored: {endpoint.GetMasterVolumeLevelScalar():.2f}, muted {endpoint.GetMute()}")

tone = OUT / "test tone.flac"
t = np.arange(8 * 44100) / 44100
sf.write(tone, np.stack([0.3 * np.sin(2 * np.pi * 440 * t), 0.3 * np.sin(2 * np.pi * 550 * t)], 1), 44100)
print(box.call("play_music", {"path": str(tone)}))
time.sleep(1.5)
first = speaker.music_ahead
time.sleep(1)
print(f"music plays: {first > 0}, decoded ahead {first / 48000:.1f}s")
print(box.call("stop_music", {}), "left:", speaker.music_ahead)
time.sleep(0.5)  # the decoder lets go of the file
tone.unlink()

mic = Microphone(EchoCanceller())
mic.start()
clap, claps, raws = ClapDetector(2), 0, []
end = time.time() + 5
while time.time() < end:
    raw = mic.blocks.get(timeout=2)[1][0]
    if not len(raw):
        continue
    raws.append(raw)
    claps += clap(raw)
mic.stop()
speaker.close()
levels = [20 * np.log10(np.sqrt(np.mean(r**2)) + 1e-9) for r in raws[10:]]
print(f"microphone: quietest {min(levels):.0f}, loudest {max(levels):.0f} dBFS, claps {claps}")
