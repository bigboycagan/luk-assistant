"""Stopping LUK, side requests, and coming back to the work. The model is a stand-in; nothing is opened and nothing sounds."""
import queue
import time
import types
from concurrent.futures import Future

import numpy as np
import pytest

from app.assistant.engine import Engine
from app.assistant.focus import Focus, holds, hushes, returns
from app.configuration.settings import Settings
from app.memory.memory import Memory
from app.memory.store import Store
from app.tools.toolbox import Toolbox


class Mind:
    """Answers with the next of its lines, and keeps what it was asked."""

    def __init__(self):
        self.words, self.steps, self.asked, self.stopped = [], [], [], 0

    def stream(self, messages):
        self.asked.append(messages)
        yield self.words.pop(0) if self.words else "Very well."

    def choose_tool(self, messages, tools, stop=None):
        self.asked.append(messages)
        step = self.steps.pop(0) if self.steps else ([], "Done.")
        if step == "wait":
            stop.wait(5)
            return [], ""
        return step

    def judge(self, question):
        return "B"

    def give_way(self):
        pass

    ask = write = think = lambda self, *a, **k: ""

    def stop_writing(self):
        self.stopped += 1


@pytest.fixture()
def luk(tmp_path):
    mind, said, ran = Mind(), [], []
    speaker = types.SimpleNamespace(busy=False, music_ahead=0, queued=0, played=0, duck=lambda on: None, stop=lambda: None, play=lambda a, r: None, stop_music=lambda: None)
    box = Toolbox(Settings(), speaker, mind)
    box.media = types.SimpleNamespace(now_playing=lambda: None, paused=lambda: False, film=lambda: False, usual="spotify", has_spotify=lambda: True, place=lambda w: "spotify")
    tts = types.SimpleNamespace(stream=lambda text, lang: said.append(text) or [np.zeros(10, np.float32)])
    e = Engine(Settings(conversation_seconds=30), types.SimpleNamespace(blocks=queue.Queue()), speaker, None, mind, tts, box, None, lambda *_: None)
    e.focus = Focus(Store("focus", {}, tmp_path))
    box.call = lambda name, args, said=None: ran.append((name, args)) or "Done, sir."  # nothing really runs
    e.said, e.ran, e.mind, e.box = said, ran, mind, box
    e.say = lambda text: (e._begin(lambda turn: e._respond(turn, text, e.lang)), rest(e))
    return e


def rest(e, seconds=5.0):
    until = time.monotonic() + seconds
    while e.replying and time.monotonic() < until:
        time.sleep(0.01)
    assert not e.replying


def heard(text):
    done = Future()
    done.set_result(text)
    return done


@pytest.mark.parametrize("text", ["Wait.", "wait wait", "Stop!", "Hold on a second.", "One moment.", "Be quiet.", "Shut up."])
def test_short_words_that_stop(text):
    assert holds(text)


@pytest.mark.parametrize("text", ["Stop the music.", "Wait for me at home.", "How long is a minute?", "", "Close the window."])
def test_words_that_do_not_stop(text):
    assert not holds(text)


def test_quiet_is_only_about_the_voice():
    assert hushes("Be quiet.") and not hushes("wait")


@pytest.mark.parametrize("text", ["Let's get back to our work.", "Where were we?"])
def test_ways_back(text):
    assert returns(text)


def test_long_noise_is_quick():
    start = time.perf_counter()
    holds("please " * 60 + "x")
    returns("tamam " * 60 + "x")
    assert time.perf_counter() - start < 0.2


def test_the_plan_survives_a_song_and_a_restart(luk, tmp_path):
    luk.mind.words = ["A fine idea. First we choose the subject.", "We were planning your space quiz, sir. Next come the questions."]
    luk.say("Let's plan a quiz about space with ten questions")
    luk.say("Play Bohemian Rhapsody on Spotify")
    assert luk.ran[-1][0] == "play_online"
    luk.focus, luk._history = Focus(Store("focus", {}, tmp_path)), []  # LUK was restarted
    luk.say("Let's get back to our work.")
    asked = luk.mind.asked[-1][-1]["content"]
    assert "quiz about space" in asked and "choose the subject" in asked and "Bohemian" not in asked
    assert "space quiz" in " ".join(luk.said)


def test_wait_stops_the_steps_and_go_on_continues_them(luk):
    luk.mind.steps = [([("scroll", {"direction": "down"})], ""), "wait"]
    luk._begin(lambda turn: luk._respond(turn, "Click the first result and then find the price list for me", "en"))
    time.sleep(0.4)
    luk.interrupt()  # the voice alone does this, before the word is understood
    rest(luk)
    luk.say("Wait.")
    count = len(luk.ran)
    assert luk.focus.request.startswith("Click the first result")
    luk.mind.steps = [([("click", {"target": "Price list"})], ""), ([], "The list is open.")]
    luk.say("Go on.")
    assert ("click", {"target": "Price list"}) in luk.ran[count:]
    assert any("Go on with this request" in m["content"] for m in luk.mind.asked[-1])
    assert not luk.focus.request


def test_a_cough_does_not_end_the_work(luk):
    luk._stay_awake()
    luk.mind.steps = ["wait"]
    luk._begin(lambda turn: luk._respond(turn, "Click the first result and then scroll down", "en"))
    time.sleep(0.3)
    luk.interrupt()
    rest(luk)
    luk.mind.steps = [([("click", {"target": "first result"})], "")]
    luk._begin(lambda turn: luk._understand(turn, heard("..."), True, np.zeros(100, np.float32)))
    rest(luk)
    assert ("click", {"target": "first result"}) in luk.ran


def test_wait_stops_the_background_work_too(luk):
    luk.box.busy, luk.box._doing = True, ("write_program", "a snake game")
    luk.say("Wait.")
    assert luk.mind.stopped == 1 and luk.focus.request == "a snake game" and "stopped" in " ".join(luk.said)
    luk.box.busy = False
    luk.say("Let's get back to work.")
    assert luk.ran[-1] == ("write_program", {"task": "a snake game"})


def test_quiet_leaves_the_background_work_alone(luk):
    luk.box.busy, luk.box._doing = True, ("write_program", "a snake game")
    luk.say("Be quiet.")
    assert luk.mind.stopped == 0 and not luk.awake


def test_overheard_words(luk):
    luk.say("Let's plan a quiz about space with ten questions")
    luk._awake_until = 0
    luk._overhear(heard("I will be home at eight"), np.zeros(10, np.float32))
    assert not luk.replying
    luk.box.media.now_playing = lambda: "A song"
    luk._overhear(heard("Let's get back to work"), np.zeros(10, np.float32))
    assert not luk.replying  # it may be the singer
    luk.box.media.now_playing = lambda: None
    luk._overhear(heard("Let's get back to work"), np.zeros(10, np.float32))
    rest(luk)
    assert "quiz about space" in luk.mind.asked[-1][-1]["content"]


def test_its_own_wait_is_an_echo(luk):
    luk._cut_in, luk._said = True, "Please wait a moment."
    assert luk._echo("Wait.")
    luk._cut_in, luk._said = True, "The tallest is Everest."
    assert not luk._echo("Wait.")


def test_the_memory_page_and_the_work_are_emptied_together(tmp_path):
    """On a memory of its own in a temporary folder."""
    focus = Focus(Store("focus", {}, tmp_path))
    memory = Memory(Store("memory", {"name": "", "address": "", "items": [], "talks": []}, tmp_path), Store("unread", [], tmp_path))
    memory.forget_also = focus.clear
    focus.heard("user", "Let's plan a quiz about space")
    assert focus.goal
    memory.forget("everything")
    assert not focus.goal and not focus.lines


def test_without_any_work_it_says_so(luk):
    luk.say("Let's get back to work")
    assert "no unfinished work" in " ".join(luk.said)
