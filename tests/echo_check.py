"""Play LUK's voice on the real speakers and check that the microphone does not take it for the user.

Usage: python tests/echo_check.py [volume 0-1]
Plays about 20 seconds of speech. The recording stays in memory and is not saved.
"""
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
from app.audio.devices import EchoCanceller, Microphone, Speaker  # noqa: E402
from app.audio.vad import VoiceDetector  # noqa: E402
from app.configuration.settings import load  # noqa: E402
from app.speech.tts import KokoroVoice  # noqa: E402

s = load()
volume = float(sys.argv[1]) if len(sys.argv) > 1 else s.volume
tts = KokoroVoice(s.voices["en"], s.voice_speed, s.voice_pitch, s.tts_device)
speech = np.concatenate([tts.synthesize("Good evening, sir. This is a short test of the echo canceller. It should not mistake my voice for yours.")])


def run(label: str, canceller, audio) -> None:
    speaker = Speaker(canceller, s.output_device, volume)
    mic = Microphone(canceller, s.input_device, speaker.latency)
    mic.start()
    time.sleep(1.0)
    while not mic.blocks.empty():
        mic.blocks.get()
    if audio is not None:
        speaker.play(audio, 24000)
    end, heard = time.time() + (len(audio) / 24000 if audio is not None else 4), []
    while time.time() < end:
        heard.append(mic.blocks.get(timeout=2)[0])
    delay = mic._delay_ms
    mic.stop()
    speaker.close()
    vad = VoiceDetector()
    probs = np.array([vad(b) for b in heard])
    run_length = longest = 0.0
    for p in probs:  # the same rule as Engine._listen while LUK is speaking
        run_length = run_length + 0.032 if p >= s.interrupt_threshold else max(0.0, run_length - 0.032)
        longest = max(longest, run_length)
    level = 20 * np.log10(np.sqrt(np.mean(np.concatenate(heard) ** 2)) + 1e-9)
    verdict = "would interrupt itself" if longest >= s.interrupt_after else "ok"
    print(f"{label}: level {level:.0f} dBFS, speech blocks {np.mean(probs >= 0.5):.0%}, longest run {longest:.2f}s, delay {delay} ms: {verdict}")


run("silence", EchoCanceller(), None)
run("speech, no cancelling", None, speech)
run("speech, cancelling", EchoCanceller(), speech)
