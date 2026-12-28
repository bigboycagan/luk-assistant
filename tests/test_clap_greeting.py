"""Two claps on the second microphone reach the greeting, without Whisper or Qwen."""
import re
import queue
import threading
import time
from concurrent.futures import Future
from types import SimpleNamespace

import numpy as np
import pytest
from test_clap import clap, scene

from app.assistant.engine import Engine
from app.assistant.manners import LINES, Manners
from app.configuration.settings import Settings
from app.memory.store import Store
from app.wakeword.phrases import arriving


class NoWake:
    def __call__(self, block, speech):
        return ""


class Speaker:
    busy, music_ahead, queued, played = False, 0, 0, 0

    def duck(self, on): ...
    def stop(self): ...
    def play(self, audio, rate): ...


def run(settings, prepare=lambda engine: None, lines=5, song="Playing my song."):
    calls, said = [], []
    quiet = SimpleNamespace(start=lambda: None, stop=lambda: None, upcoming=lambda *_, **__: ["call Ali, at 17:00"])
    tools = SimpleNamespace(reminders=quiet, gate=SimpleNamespace(pending=None, extend=lambda: None), then="", busy=False, research=SimpleNamespace(stopped=threading.Event()), workshop=SimpleNamespace(on=False), unfinished=lambda: [], memory=SimpleNamespace(address="", prompt=lambda: "", worth_reading=False), music=SimpleNamespace(stop=lambda: None),
                            media=SimpleNamespace(now_playing=lambda: None, film=lambda: False, position=lambda: None), speak_at=lambda: 0, play_song=lambda stop: calls.append("song") or song)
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
    assert calls == ["song"]
    assert said[0].startswith("Good ")
    assert any("call Ali" in line for line in said)


def talked_just_now(engine):
    engine._last_talk = time.monotonic()


def test_two_claps_in_the_middle_of_the_day_get_the_song_and_a_few_words():
    calls, said = run(Settings(greeting_song="song.mp3", warnings=False), talked_just_now, 1)
    pools = LINES["en"]
    assert calls == ["song"] and len(said) == 1
    night = re.search(r"\b0[0-5]:\d\d", said[0]) or "Sleep is said" in said[0] or "still going" in said[0]  # between 2 and 5 it may remark on the hour instead
    assert night or said[0] in pools["clap"] + pools["clap_witty"] + pools["clap_night"] + pools["praise"]


def test_claps_leave_a_song_alone_that_already_plays_on_spotify():
    calls, said = run(Settings(spotify_song="spotify:track:39shmbIHICJ2Wxnk1fPSdz", warnings=False), talked_just_now, 0, "Already playing.")
    assert calls == ["song"] and said == []


def test_the_song_on_claps_can_be_turned_off():
    calls, said = run(Settings(greeting_song="song.mp3", clap_song=False, warnings=False), talked_just_now, 1)
    assert calls == [] and len(said) == 1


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


@pytest.mark.parametrize("text, called, home", [
    ("Wake up, daddy's home.", False, True), ("Wake up! Daddy's home!", False, True), ("Daddy's home", False, True), ("Hey, wake up, daddy is home", False, True), ("Wake up, Daddy's back.", False, True),
    ("I'm home", False, False), ("I'm home", True, True), ("Wake up", True, True),
    ("You know your daddy's home and it's time to play", False, False), ("Kids, daddy's home, come and say hello", False, False), ("Is daddy home?", True, False), ("Wake me up at seven", True, False),
    ("I'm back at the office tomorrow", True, False)])
def test_words_of_an_arrival(text, called, home):
    assert arriving(text, called) == home


def arrive(text, playing=None, was_awake=False, film=True):
    """Skips the claps: the words come as if Whisper had just written them."""
    events = []

    def prepare(engine):
        engine._clapped = lambda raw: False
        engine._emit = lambda kind, value: events.append(kind)
        engine.tools.media.now_playing, engine.tools.media.film = lambda: playing, lambda: film and bool(playing)
        words = Future()
        words.set_result(text)
        engine._begin(lambda turn: engine._understand(turn, words, was_awake, np.zeros(16000, np.float32)))

    calls, said = run(Settings(greeting_song="song.mp3", warnings=False), prepare, 3 if playing is None else 0)
    return calls, said, events


def test_daddys_home_is_answered_with_the_song_and_what_is_waiting():
    calls, said, events = arrive("Wake up, daddy's home!")
    assert calls == ["song"] and "called" in events  # the glass opens
    assert " ".join(said).startswith(tuple(LINES["en"]["arrival"])) and any("call Ali" in line for line in said)


def test_daddys_home_from_a_film_or_a_song_is_ignored_unless_luk_is_called():
    calls, said, events = arrive("Daddy's home", playing="Some film")
    assert not calls and not said and "called" not in events
    assert not arrive("Wake up, daddy's home", playing="Some film")[0]
    assert arrive("Hey Luke, daddy's home", playing="Some film")[0] == ["song"]
    assert not arrive("Daddy's home", playing="A song", film=False)[0]
    assert arrive("Wake up, daddy's home", playing="A song", film=False)[0] == ["song"]  # over the user's own music


def test_the_words_are_heard_through_the_whole_chain():
    """The detector says that someone is home, and Whisper is asked for the English words by way of the service."""
    from app.assistant.service import Hearing

    asked = []
    hearing = Hearing()
    hearing._model = SimpleNamespace(transcribe=lambda audio, lang=None: asked.append(lang) or "Wake up, daddy's home!")
    hearing._there.set()

    def prepare(engine):
        engine.stt, engine._clapped, count = hearing, lambda raw: False, iter(range(10**6))
        engine._vad = SimpleNamespace(reset=lambda: None)
        probs = iter([0.9] * 30)
        engine._vad = type("Vad", (), {"__call__": lambda self, block: next(probs, 0.0), "reset": lambda self: None})()
        engine._wake = lambda block, speech: "DADDY'S_HOME" if next(count) == 25 else ""

    calls, said = run(Settings(greeting_song="song.mp3", warnings=False), prepare, 3)
    assert asked == ["en"] and calls == ["song"] and " ".join(said).startswith(tuple(LINES["en"]["arrival"]))


def test_luk_waits_for_the_sixth_second_of_the_song():
    times = {}

    def prepare(engine):
        talked_just_now(engine)
        engine.tools.speak_at = lambda: 1.5
        engine.tools.media.position = lambda: times.setdefault("asked", time.monotonic()) and 0.5
        speak = engine.tts.stream
        engine.tts.stream = lambda text, lang: times.setdefault("spoke", time.monotonic()) and speak(text, lang)

    run(Settings(greeting_song="song.mp3", warnings=False), prepare, 1)
    assert 0.9 < times["spoke"] - times["asked"] < 1.4
