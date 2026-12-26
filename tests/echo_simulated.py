"""Echo cancellation with a simulated room: LUK's voice returns delayed, reflected and quieter."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
from app.audio.devices import MIC_FRAME, OUT_FRAME, EchoCanceller  # noqa: E402
from app.audio.vad import BLOCK, VoiceDetector  # noqa: E402
from app.configuration.settings import load  # noqa: E402
from app.speech.tts import KokoroVoice  # noqa: E402

s = load()
tts = KokoroVoice(s.voices["en"], s.voice_speed, s.voice_pitch, s.tts_device)
resample = lambda a, r, t: np.interp(np.arange(0, len(a), r / t), np.arange(len(a)), a).astype(np.float32)  # noqa: E731
far24 = tts.synthesize("Good evening, sir. The tide is caused by the pull of the moon, and it rises twice a day. Shall I go on? " * 2)
tts.voices, tts.pitch = {"en": "bm_george"}, 1.0
near = resample(tts.synthesize("Stop, please. What time is it?"), 24000, 16000)
far48, far16 = resample(far24, 24000, 48000), resample(far24, 24000, 16000)
rng = np.random.default_rng(1)
room = np.zeros(3200, np.float32)
room[480] = 1.0  # 30 ms direct path, then a decaying tail
room[481:] = rng.normal(0, 1, 2719) * np.exp(-np.arange(2719) / 500) * 0.12


def longest_run(audio):
    vad, run, best, at = VoiceDetector(), 0.0, 0.0, None
    for i in range(0, len(audio) - BLOCK, BLOCK):
        run = run + 0.032 if vad(audio[i : i + BLOCK]) >= s.interrupt_threshold else max(0.0, run - 0.032)
        best = max(best, run)
        if at is None and run >= s.interrupt_after:
            at = i / 16000
    return best, at


for gain in (0.1, 0.3, 0.6):
    echo = np.convolve(far16, room)[: len(far16)] * gain
    for label, start in (("LUK alone", None), ("user interrupts", 8.0)):
        mic = echo + rng.normal(0, 0.0008, len(echo)).astype(np.float32)
        if start:
            i = int(start * 16000)
            mic[i : i + len(near)] += near[: len(mic) - i] * 0.5
        canceller, out = EchoCanceller(), []
        for f in range(min(len(mic) // MIC_FRAME, len(far48) // OUT_FRAME)):
            canceller.played(far48[f * OUT_FRAME : (f + 1) * OUT_FRAME])
            out.append(canceller.heard(mic[f * MIC_FRAME : (f + 1) * MIC_FRAME], 30))
        raw, clean = longest_run(mic), longest_run(np.concatenate(out))
        print(f"echo gain {gain}, {label}: without canceller triggers at {raw[1]}, with canceller longest run {clean[0]:.2f}s, triggers at {clean[1]}")
