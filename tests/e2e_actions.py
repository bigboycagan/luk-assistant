"""Wake word, commands, confirmation and claps through the real models. Launching is recorded, not done.

Usage: python tests/e2e_actions.py
"""
import logging
import os
import tempfile
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-e2e-")
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))
from e2e_conversation import FakeMic, FakeSpeaker  # noqa: E402
from test_clap import clap  # noqa: E402

from app.assistant.engine import Engine  # noqa: E402
from app.assistant.persona import system_prompt  # noqa: E402
from app.configuration.settings import Settings  # noqa: E402
from app.llm.ollama import OllamaChat  # noqa: E402
from app.speech.stt import SpeechRecognizer  # noqa: E402
from app.speech.tts import KokoroVoice  # noqa: E402
from app.speech.voice import Voice  # noqa: E402
from app.tools import system  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402
from app.wakeword.spotter import WakeWord  # noqa: E402

logging.basicConfig(level=logging.WARNING)
s = Settings(conversation_seconds=9, briefing=False)
if len(sys.argv) > 1:
    s.num_gpu = int(sys.argv[1])
tts, user = Voice(s), KokoroVoice("am_michael", 1.0, 1.0, "cuda")
stt = SpeechRecognizer(s.whisper_model, "en", s.whisper_device, s.whisper_compute)
llm = OllamaChat(s.ollama_url, s.llm_model, s.num_ctx, s.num_gpu, s.temperature, s.max_tokens)
llm.warm_up(system_prompt("en"))
tts.load("en")
mic, speaker = FakeMic(), FakeSpeaker()
tools = Toolbox(s, speaker)

done = []  # what would have been launched
popen = subprocess.Popen


def fake_popen(arguments, *a, **k):
    if str(arguments[0]).endswith(("explorer.exe", "zen.exe", "chrome.exe", "msedge.exe")):
        done.append(arguments[1])
        return None
    return popen(arguments, *a, **k)


subprocess.Popen = fake_popen
webbrowser.open = lambda url: done.append(url)
os.startfile = lambda path: done.append(path)
system.run_approved_command.__globals__["COMMANDS"]["restart"] = (["cmd", "/c", "echo", "pretend"], "Restarting (pretend).", "Shall I restart the computer? Unsaved work will be lost.")
system._endpoint = lambda: type("V", (), {"GetMasterVolumeLevelScalar": lambda _: 0.5, "SetMute": lambda *_: None,
                                         "SetMasterVolumeLevelScalar": lambda _, v, __: done.append(f"volume {v}")})()

seen, state = [], {"now": ""}


def on_event(kind, data):
    seen.append((kind, data))
    if kind == "state":
        state["now"] = data
    if kind == "error":
        print("  ERROR", data)


def voice(text):
    audio = user.synthesize(text)
    return np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio).astype(np.float32) * 0.6


engine = Engine(s, mic, speaker, stt, llm, tts, tools, WakeWord(), on_event)
engine.start()
time.sleep(0.5)


def say(text, reply=True, audio=None):
    done.clear()
    seen.clear()
    clip = voice(text) if audio is None else audio
    mic.say(clip)
    time.sleep(len(clip) / 16000 + 1.2)
    limit = time.time() + 25
    while engine.replying and time.time() < limit:
        time.sleep(0.02)
    time.sleep(0.15)
    said = [d for k, d in seen if k == "luk"]
    ms = [d for k, d in seen if k == "metrics"]
    times = {k: v for k, v in (ms[-1] if ms else {}).items() if k != "transcribed"}
    flag = "" if bool(said) == reply else "   <-- UNEXPECTED"
    print(f"> {text}\n    LUK: {said[-1] if said else '(silent)'}\n    did: {done}  {times}{flag}", flush=True)


print("state at start:", state["now"])
say("I think it will rain today, take a look outside.", reply=False)
say("Good luck with your exam tomorrow.", reply=False)
say("Hey Luke, open YouTube.")
say("Open Steam.")
say("Find my holiday photos.")
say("Open that folder.")
say("Search for Linux gaming in Chrome.")
say("Tell me my GPU temperature.")
say("Set the volume to 30 percent.")
say("Open CMD.")
say("Could you get Discord going for me? I want to start it.")
say("Launch Steam and then open the calculator.")
say("Restart the computer.")
say("No.")
say("Restart the computer.")
say("Yes, please.")
say("Delete my homework folder.")
say("What is the difference between RAM and storage?")
print("waiting for LUK to rest...")
time.sleep(10)
print("state:", state["now"])
say("Open Steam.", reply=False)
say("Hey Luke.")
time.sleep(10)
rng = np.random.default_rng(3)
two = np.concatenate([clap(rng, 0.4), np.zeros(4000, np.float32), clap(rng, 0.4), np.zeros(3000, np.float32)])
say("[two claps]", audio=two)
engine.stop()
llm.release()
