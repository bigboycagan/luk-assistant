"""A silent session with a taught voice, a stranger, the weather and workshop mode, through the real models but without Qwen.

Whisper and Kokoro run on the CPU here, so LUK can stay open. Usage: python tests/e2e_companion.py"""
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-e2e-")
sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np  # noqa: E402
from e2e_conversation import FakeMic, FakeSpeaker  # noqa: E402

from app.assistant.engine import Engine  # noqa: E402
from app.configuration.settings import Settings  # noqa: E402
from app.speech.stt import SpeechRecognizer  # noqa: E402
from app.speech.tts import KokoroVoice  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402
from app.wakeword.spotter import WakeWord  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.WARNING, stream=sys.stdout)
logging.getLogger("luk").setLevel(logging.INFO)
s = Settings(briefing=False, warnings=False)
people = {name: KokoroVoice(name, 1.0, 1.0, "cpu") for name in ("am_michael", "bm_daniel")}
mic, speaker, seen = FakeMic(), FakeSpeaker(), []


class Mute:
    """LUK's own voice is not the subject here."""

    def stream(self, text, lang):
        yield np.zeros(4800, np.float32)


tools = Toolbox(s, speaker)
engine = Engine(s, mic, speaker, SpeechRecognizer(s.whisper_model, "en", "cpu", "int8"), None, Mute(), tools, WakeWord(), lambda kind, data: seen.append((kind, data)))
engine.start()
wrong = 0


def say(who, text, expect):
    """expect: a part of LUK's answer, or None for silence"""
    global wrong
    seen.clear()
    audio = people[who].synthesize(text)
    audio = np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio).astype(np.float32) * 0.6
    mic.say(audio)
    time.sleep(len(audio) / 16000 + 1)
    limit = time.time() + (3 if expect is None else 12)
    while time.time() < limit and not any(k == "luk" for k, _ in seen):
        time.sleep(0.05)
    while engine.replying and time.time() < limit:
        time.sleep(0.05)
    said = " ".join(str(d) for k, d in seen if k == "luk")
    good = not said if expect is None else bool(said) and expect in said
    wrong += not good
    print(f"{'' if good else 'WRONG '}{who}: {text}\n    LUK: {said or '(silent)'}", flush=True)


say("bm_daniel", "Hey Luke, what time is it?", "It is")
say("am_michael", "Hey Luke, learn my voice.", "Please repeat")
while engine._lesson and wrong < 4:
    say("am_michael", engine._lesson.sentence, "")
print("known:", engine.owner.known)
say("am_michael", "Hey Luke, I live in Ankara.", "Ankara")
say("bm_daniel", "Hey Luke, turn on workshop mode.", "recognise")
say("am_michael", "Hey Luke, what's the weather tomorrow?", "Tomorrow in Ankara")
say("bm_daniel", "What time is it now?", None)
say("am_michael", "Turn on workshop mode.", "Workshop mode is on")
say("am_michael", "Turn off workshop mode.", "Workshop mode is off")
say("am_michael", "Good morning.", "Good morning")
print("setting only_me:", s.only_me, "| wrong:", wrong)
engine.stop()
os._exit(0)
