"""Two claps on the second microphone reach the greeting, without Whisper or Qwen."""
import queue
import threading
import time
from types import SimpleNamespace

import numpy as np
from test_clap import clap, scene

from app.assistant.engine import Engine
from app.assistant.manners import LINES, Manners
from app.configuration.settings import Settings
from app.memory.store import Store


class NoWake:
    def __call__(self, block, speech):
        return ""


class Speaker:
    busy, music_ahead, queued, played = False, 0, 0, 0

    def duck(self, on): ...
    def stop(self): ...
    def play(self, audio, rate): ...


def run(settings, prepare=lambda engine: None, lines=5):
    calls, said = [], []
    quiet = SimpleNamespace(start=lambda: None, stop=lambda: None, upcoming=lambda *_, **__: ["call Ali, at 17:00"])
    tools = SimpleNamespace(reminders=quiet, gate=SimpleNamespace(pending=None, extend=lambda: None), then="", busy=False, research=SimpleNamespace(stopped=threading.Event()), workshop=SimpleNamespace(on=False), unfinished=lambda: [], memory=SimpleNamespace(address="", prompt=lambda: "", worth_reading=False), music=SimpleNamespace(stop=lambda: None),
                            call=lambda name, args: calls.append((name, args)) or "Playing my song.")
    mic = SimpleNamespace(blocks=queue.Queue())
    tts = SimpleNamespace(stream=lambda text, lang: said.append(text) or [np.zeros(100, np.float32)])
    engine = Engine(settings, mic, Speaker(), None, None, tts, tools, NoWake(), lambda *_: None)
    rng = np.random.default_rng(0)
    audio = scene([(1.0, clap(rng, 0.1)), (1.4, clap(rng, 0.1))], seconds=2.5)
    silence = np.zeros(512, np.float32)
    prepare(engine)
    engine.start()
    for i in range(0, len(audio) - 511, 512):
        mic.blocks.put((silence, [silence, audio[i : i + 512]]))
    deadline = time.time() + 10
    while len(said) < lines and time.time() < deadline:
        time.sleep(0.05)
    time.sleep(0.2)
    engine.stop()
    return calls, said


def test_two_claps_after_a_long_silence_are_an_entrance():
    calls, said = run(Settings(greeting_song="song.mp3", warnings=False))
    assert calls == [("play_music", {"path": "my song"})]
    assert said[0].startswith("Good ")
    assert any("call Ali" in line for line in said)


def talked_just_now(engine):
    engine._last_talk = time.monotonic()


def test_two_claps_in_the_middle_of_the_day_get_a_few_words():
    calls, said = run(Settings(greeting_song="song.mp3", warnings=False), talked_just_now, 1)
    pools = LINES["en"]
    assert calls == [] and len(said) == 1
    assert said[0] in pools["clap"] + pools["clap_witty"] + pools["clap_night"]


def test_cooldown():
    def deaf(engine):
        talked_just_now(engine)
        engine._deaf_to_claps = time.monotonic() + 60

    _, said = run(Settings(warnings=False), deaf, 0)
    assert said == []


def test_lines_do_not_repeat():
    manners = Manners(Store("recent_test", []))
    said = [manners.say("clap_witty", "en") for _ in range(9)]
    assert len(set(said)) == 9
