"""Focus by voice, without a microphone, a model or a sound: when a sentence ends, what it means, and what the small sheet shows."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace as S

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest

from app.focus import spoken
from app.focus.ear import SECONDS, Ear
from app.focus.finder import Item
from app.tools.screen import Spot
from tests.test_focus_agent import Mind, _run, bar, wait, world  # noqa: F401 - bar and world are fixtures

QUIET, VOICE = 0.0, 1.0
BLOCK = np.zeros(512, np.float32)


@pytest.fixture
def ear(world):  # noqa: F811
    said, log = [], []
    service = world.service
    engine = service.engine
    engine._stt_pool, engine._allowed = ThreadPoolExecutor(1), lambda audio: log.append("voice") or service.mine
    engine.interrupt = lambda: log.append("interrupt")
    engine.type, engine.called = lambda text: log.append(("luk", text)), lambda: log.append("called")
    service.mine, service.mic = True, S(active=True)
    service.speaker = S(busy=False, duck=lambda on: log.append(("duck", on)))
    service.hearing = S(both=lambda audio, complete: said[0] if isinstance(said[0], tuple) else (said[0], ""))
    service.llm.give_way = lambda: None
    made = service.ear = Ear(service, world.agent, lambda: None)
    made.said, made.log = said, log
    return made


def speak(ear, *text, seconds=0.5, pause=0.0):
    ear.said[:] = [text if len(text) > 1 else text[0]]
    for _ in range(int(seconds / SECONDS)):
        ear.hear(BLOCK, VOICE)
    silence(ear, pause)


def silence(ear, seconds):
    for _ in range(round(seconds / SECONDS)):
        ear.hear(BLOCK, QUIET)
        time.sleep(0.003)  # the writing runs beside it


def settle(ear):
    ear._work.submit(lambda: None).result(5)


@pytest.mark.parametrize("text, step", [
    ("Scroll down.", ("scroll", {"direction": "down"})),
    ("Can you go back please?", ("press_key", {"key": "back"})), ("Go back to Chrome.", ("window", {"handle": 7})),
    ("type hello world", ("type_text", {"text": "hello world"})), ("Copy that", ("press_key", {"key": "copy"})),
    ("Close it.", ("close_window", {"name": "this"})), ("Compose", ("click", {"target": "Compose"})), ("Write an email to Ali", None), ("Mail", None), ("I had a long day", None)])
def test_what_is_said_plainly_needs_no_model(text, step):
    spots = [Spot("Compose", "button", 5, 5), Spot("Mail", "text", 9, 9)]
    assert spoken.route(text, lambda name: 7 if "chrome" in name.lower() else 0, lambda: spots) == step


def test_its_name():
    assert spoken.after_name("Hey Focus, scroll down.") == "scroll down." and spoken.after_name("Hey, fokus.") == ""
    assert spoken.after_name("We focus on the exam") is None and spoken.after_name("Hey Luke, open it") is None


def test_a_complete_command_runs_in_the_first_short_pause(ear, world):  # noqa: F811
    assert ear.open()
    speak(ear, "open spotify", pause=0.35)
    settle(ear)
    wait(world.agent, "done")
    assert world.tools.did == [("open_app", {"application_name": "Spotify"}, None)] and world.agent.took < 0.5 and ear.on


def test_other_words_wait_for_more(ear, world):  # noqa: F811
    ear.open()
    speak(ear, "find me something", pause=0.4)
    assert ear.speaking and not world.service.llm.log
    speak(ear, "find me something nice to read", pause=0.8)
    settle(ear)
    wait(world.agent, "done")
    assert not ear.speaking and "find me something nice to read" in world.service.llm.log[0]


def test_held_down_only_letting_go_ends_the_sentence(ear, world):  # noqa: F811
    ear.open()
    ear.hold()
    speak(ear, "open spotify", pause=1.5)
    assert ear.speaking and not world.tools.did
    ear.let_go()
    silence(ear, 0.05)
    settle(ear)
    wait(world.agent, "done")
    assert world.tools.did and not ear.on and "voice" not in ear.log  # who holds the key sits at the PC


def test_held_and_let_go_without_a_word_closes_it(ear):
    ear.open()
    ear.hold()
    ear.let_go()
    silence(ear, 0.05)
    assert not ear.on


def test_another_voice_does_nothing(ear, world):  # noqa: F811
    world.service.mine = False
    ear.open()
    speak(ear, "open spotify", pause=0.7)
    settle(ear)
    assert not world.tools.did and ear.note and ear.on


def test_a_name_that_nobody_said_closes_it_again(ear, world):  # noqa: F811
    ear.open([BLOCK] * 10, named=True)
    speak(ear, "hey folks open spotify", pause=0.8)
    settle(ear)
    assert not ear.on and not world.tools.did


def test_name_and_command_in_one_breath(ear, world):  # noqa: F811
    ear.open([BLOCK] * 10, named=True)
    speak(ear, "Hey Focus, open Spotify", pause=0.7)
    settle(ear)
    wait(world.agent, "done")
    assert world.tools.did and ear.on


def test_luk_can_be_called_from_there(ear):
    ear.open()
    speak(ear, "Hey Luke, what time is it?", pause=0.8)
    settle(ear)
    assert not ear.on and ("luk", "what time is it?") in ear.log


def test_another_reading_counts_if_only_that_is_a_command(ear, world):  # noqa: F811
    ear.open()
    speak(ear, "turn it to me", "open spotify", pause=0.7)
    settle(ear)
    wait(world.agent, "done")
    assert world.tools.did


def test_that_is_all(ear, world):  # noqa: F811
    ear.open()
    speak(ear, "That's all.", pause=0.4)
    settle(ear)
    assert not ear.on and not world.tools.did


def test_it_does_not_listen_for_ever(ear):
    ear.open()
    ear._until = time.monotonic() - 1
    silence(ear, 0.05)
    assert not ear.on


@pytest.mark.parametrize("words, done", [("yes", ["closed"]), ("no", [])])
def test_a_question_is_answered_by_voice(ear, world, words, done):  # noqa: F811
    world.service.llm.steps = [([("close_window", {"name": "Mail"})], "")]
    ear.open()
    speak(ear, "tidy up here please", pause=0.8)
    settle(ear)
    wait(world.agent, "asking")
    speak(ear, words, pause=0.4)
    settle(ear)
    wait(world.agent, "done")
    assert world.tools.did == done


def test_words_for_somebody_else_do_nothing(ear, world):  # noqa: F811
    world.service.llm.next_line = lambda *a: "ignore"
    ear.open()
    speak(ear, "did you feed the cat this morning", pause=0.8)
    settle(ear)
    wait(world.agent, "done")
    assert "not meant for me" in world.agent.line and not world.tools.did  # it says why nothing happens


def test_again(world):  # noqa: F811
    world.agent.run(Item("do", "open spotify", "", "open spotify"))
    wait(world.agent, "done")
    world.agent.hear("again")
    wait(world.agent, "done")
    world.agent._thread.join(2)
    assert len(world.tools.did) == 2


def test_the_sheet_listens_without_the_keyboard_and_goes_when_the_ear_closes(ear, bar, world):  # noqa: F811
    bar._shell.service.levels = lambda: (0.1, 0.0)
    world.agent.brief = False
    assert bar.listen() and bar.isVisible() and bar.voice and not bar.isActiveWindow() and bar._body.width() < 500
    ear.heard, ear.state = "open spotify", "writing"
    bar.refresh()
    assert bar.input.placeholderText() == "open spotify"
    world.agent.rounds += 1
    world.agent.state, world.agent.line = "done", "It is 12 degrees in Istanbul."
    ear.state = "listening"
    bar.refresh()
    bar.run(0.4)
    assert bar.reply.text() == "It is 12 degrees in Istanbul." and bar._body.geometry().bottom() < bar.height()
    ear.state = "hearing"  # the user speaks again
    bar.refresh()
    assert not bar.reply.text()
    ear.close()
    bar.refresh()
    bar.run(0.7)
    assert not bar.isVisible() and not bar.voice and not bar._timer.isActive()


def test_from_listening_to_typing(ear, bar):  # noqa: F811
    bar._shell.service.levels = lambda: (0.0, 0.0)
    bar.listen()
    bar.open()
    assert not ear.on and not bar.voice and not bar.input.isReadOnly() and bar._body.width() == 600 and bar.found.items


def test_without_a_microphone_it_says_so(ear, bar, world):  # noqa: F811
    world.service.mic.active = False
    assert not bar.listen() and not bar.isVisible()
