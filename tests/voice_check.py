"""Voice recognition with the real model and synthetic speakers. Nothing is played. Usage: python tests/voice_check.py [voices...]"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-voice-")
sys.path.insert(0, str(Path(__file__).parents[1]))
import numpy as np  # noqa: E402

from app.audio.owner import SENTENCES, Lesson, Owner  # noqa: E402
from app.speech.tts import KokoroVoice  # noqa: E402

TALK = ["Hey Luke, open YouTube and play something.", "What is the weather like tomorrow?", "Yes, please.", "Stop."]
voices = sys.argv[1:] or ["am_michael", "am_adam", "am_fenrir", "bm_daniel", "af_heart", "bf_emma"]
rng = np.random.default_rng(0)


def clip(voice, text):
    audio = voice.synthesize(text)
    audio = np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio)
    audio = np.concatenate([np.zeros(4800), audio, np.zeros(8000)])  # as it comes from the microphone, with pauses
    return (audio + rng.normal(0, 0.002, len(audio))).astype(np.float32)


made = {}
for name in voices:
    voice = KokoroVoice(name, 1.0, 1.0, "cpu")
    made[name] = [clip(voice, t) for t in SENTENCES["en"]], [clip(voice, t) for t in TALK]
right = {"user": [0, 0], "others": [0, 0], "user, short": [0, 0], "others, short": [0, 0]}
for name in voices:
    owner = Owner()
    owner.forget()
    lesson = Lesson(owner, "en")
    steps = [lesson.hear(text, audio) for text, audio in zip(SENTENCES["en"], made[name][0])]
    print(name, steps, "limit", owner._store.value.get("limit"))
    if not owner.known:
        continue
    for other in voices:
        for i, audio in enumerate(made[other][1]):
            tally = right[("user" if other == name else "others") + (", short" if i >= 2 else "")]
            tally[0] += owner.is_speaking(audio) == (other == name)
            tally[1] += 1
for who, (good, all_) in right.items():
    print(f"{who}: {good} of {all_} right")
