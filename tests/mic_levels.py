"""Level and bandwidth of every microphone, and what the clap detector makes of it. Nothing is saved.

Usage: python tests/mic_levels.py [seconds]
"""
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

sys.path.insert(0, str(Path(__file__).parents[1]))
from app.audio.clap import ClapDetector  # noqa: E402
from app.audio.devices import _default, _extra  # noqa: E402
from app.tools import system  # noqa: E402

seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 6
api = next(i for i, a in enumerate(sd.query_hostapis()) if "WASAPI" in a["name"])
default = _default("input")
print("output:", sd.query_devices(_default("output"))["name"], "| Windows sound silent:", system.is_silent())


def listen(index, name):
    try:
        got = []
        with sd.InputStream(samplerate=16000, channels=1, blocksize=160, dtype="float32", device=index,
                            extra_settings=_extra(index), callback=lambda d, *_: got.append(d[:, 0].copy())) as stream:
            time.sleep(seconds)
            latency = stream.latency
    except Exception as error:
        results.append(f"{name}: cannot open: {error}")
        return
    audio = np.concatenate(got)
    levels = 20 * np.log10(np.sqrt(np.mean(audio[: len(audio) // 80 * 80].reshape(-1, 80) ** 2, axis=1)) + 1e-9)
    power = np.abs(np.fft.rfft(audio)) ** 2
    freqs = np.fft.rfftfreq(len(audio), 1 / 16000)
    high = 10 * np.log10((power[freqs > 4000].sum() + 1e-12) / (power.sum() + 1e-12))
    clap = ClapDetector(1)
    claps = sum(clap(audio[i : i + 512]) for i in range(0, len(audio) - 512, 512))
    results.append(f"{name}{' [default]' if index == default else ''}: {len(audio) / 16000:.1f}s, 5 ms levels dBFS "
                   f"10%={np.percentile(levels, 10):.0f} median={np.median(levels):.0f} 99%={np.percentile(levels, 99):.0f} "
                   f"max={levels.max():.0f}, zeros {np.mean(audio == 0):.0%}, above 4 kHz {high:.0f} dB, latency {latency:.2f}s, claps {claps}")


results = []
for i, d in enumerate(sd.query_devices()):  # one after another: WASAPI opens only on the main thread
    if d["hostapi"] == api and d["max_input_channels"]:
        listen(i, d["name"])
print("\n".join(results))
