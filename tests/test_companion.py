"""Research, weather, the morning, workshop mode and the user's voice. No network, no Qwen, no microphone."""
import json
import threading
import time
import types
from concurrent.futures import Future

import numpy as np
import pytest

from app.assistant.engine import _DISMISS, Engine
from app.audio.owner import SENTENCES, Lesson, Owner
from app.configuration.settings import Settings
from app.memory.store import Store
from app.tools import router, weather
from app.tools.base import ToolError
from app.tools.briefs import Researcher, Source, _public, plain
from app.tools.toolbox import Toolbox
from app.tools.weather import Weather
from app.tools.workshop import Workshop, _alike, error_in


@pytest.fixture
def box():
    return Toolbox(Settings(), types.SimpleNamespace(stop_music=lambda: None, music_ahead=0))


@pytest.mark.parametrize("said,tool,value", [
    ("Research thermal paste for laptops and brief me.", "research_and_brief", "thermal paste for laptops"), ("Look into black holes and tell me what you find", "research_and_brief", "black holes"),
    ("Do some research on Roblox marketing", "research_and_brief", "Roblox marketing"), ("Brief me on quantum computers", "research_and_brief", "quantum computers"),
    ("Brief me", "briefing", None), ("What did you find?", "tell_research", None), ("Stop the research", "cancel_research", None), ("Open the notes", "open_research", None),
    ("Good morning.", "good_morning", None), ("Start the morning protocol", "good_morning", None), ("What's the weather like?", "get_weather", "home"),
    ("What's the weather in New York tomorrow?", "get_weather", "New York"), ("Will it rain tomorrow?", "get_weather", "tomorrow"), ("I live in Ankara", "live_in", "Ankara"),
    ("Workshop mode", "workshop", "on"), ("Turn on workshop mode", "workshop", "on"), ("Turn off workshop mode", "workshop", "off"), ("Learn my voice", "learn_my_voice", None),
    ("Only listen to me", "listen_to", "me"), ("Listen to everyone", "listen_to", "everyone"), ("Game mode", "start_mode", "game")])
def test_english(box, said, tool, value):
    found = router.route(said, box)
    assert found and found[0] == tool, found
    assert value is None or value in found[1].values()


@pytest.mark.parametrize("said", ["stop", "never mind, luke", "goodbye, luke"])
def test_be_quiet(said):
    assert _DISMISS.fullmatch(said)


# Research

PAGE = "<html><nav>Menu menu menu menu menu menu menu menu menu menu menu</nav><script>var a = 'a long line of code that nobody should ever read'</script>" \
       "<p>Liquid metal conducts heat about ten times better than ordinary paste does.</p><p>Short.</p></html>"


def test_a_page_becomes_text():
    assert plain(PAGE) == "Liquid metal conducts heat about ten times better than ordinary paste does."


@pytest.mark.parametrize("url", ["http://127.0.0.1/x", "http://192.168.1.1/", "file:///c:/x", "http://localhost:11434/api"])
def test_the_home_network_is_not_read(url):
    assert not _public(url)


def think(rules, text, limit, schema, cancelled):
    if schema and "queries" in schema["properties"]:
        return json.dumps({"queries": ["thermal paste"], "wikipedia": "Thermal paste", "site": "superuser"})
    if schema and "facts" in schema["properties"]:
        good = "Paste test" in text
        return json.dumps({"about_the_topic": good, "facts": ["It conducts heat."] if good else ["A story about aircon."]})
    if schema:
        return '{"numbers": [2, 1, 99]}'
    return "Use liquid metal. It conducts best."


@pytest.fixture
def sources(monkeypatch):
    monkeypatch.setattr(Researcher, "_wikipedia", staticmethod(lambda web, q, lang: pytest.fail("no contact address, no Wikipedia")))
    monkeypatch.setattr(Researcher, "_summary", staticmethod(lambda web, q: [Source("Thermal paste", "Wikipedia by way of DuckDuckGo", "w")]))
    monkeypatch.setattr(Researcher, "_papers", staticmethod(lambda web, q: []))
    monkeypatch.setattr(Researcher, "_news", staticmethod(lambda web, q: [Source("Paste test", "tomshardware.com", "t")]))
    monkeypatch.setattr(Researcher, "_answers", staticmethod(lambda web, q, site: []))
    monkeypatch.setattr(Researcher, "_read", lambda self, web, source: setattr(source, "text", "x" * 300))


def test_research_is_told_and_written_down(sources, tmp_path):
    told, done = [], threading.Event()
    r = Researcher(think, tmp_path, Store("r", "", tmp_path))
    assert r.start("thermal: paste?", "Answer in English.", lambda line: (told.append(line()), done.set())).startswith("I'll look into")
    assert done.wait(20) and told == ["Use liquid metal. It conducts best."] and not r.topic and not r.cut_off()
    notes = r.last.read_text(encoding="utf-8")
    assert "- It conducts heat." in notes and "aircon" not in notes and "tomshardware" not in r.last.name


def test_research_that_was_cut_off_is_mentioned_once(tmp_path):
    Store("r", "", tmp_path).set("black holes")
    r = Researcher(think, tmp_path, Store("r", "", tmp_path))
    assert r.cut_off() == "black holes" and r.cut_off() == ""


def test_cancelled_research_says_nothing(sources, tmp_path):
    told, go = [], threading.Event()

    def slow(*args):
        go.wait(5)
        return think(*args)

    r = Researcher(slow, tmp_path, Store("r", "", tmp_path))
    r.start("paste", "", told.append)
    with pytest.raises(ToolError):
        r.start("another", "", told.append)
    r.cancel()
    go.set()
    time.sleep(0.3)
    assert not told and not r.last


# Weather and the morning

class Reply:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


@pytest.fixture
def sky(monkeypatch):
    def get(url, params, timeout):
        if "geocoding" in url:
            return Reply({"results": [{"name": params["name"], "latitude": 1, "longitude": 2}]} if params["name"] != "Nowhere" else {})
        return Reply({"current": {"temperature_2m": -0.8, "weather_code": 71},
                      "daily": {"temperature_2m_max": [4.4, 6], "temperature_2m_min": [-3, -2], "precipitation_probability_max": [20, 80], "weather_code": [71, 61]}})

    monkeypatch.setattr(weather.httpx, "get", get)


def test_weather(sky, tmp_path):
    w = Weather(Store("home", {}, tmp_path))
    with pytest.raises(ToolError, match="which city"):
        w.tell()
    assert w.live_in("Ankara'da") == "I've noted that you live in Ankara."
    assert w.tell() == "In Ankara it is -1 degrees and light snow, with a high of 4 today."
    assert w.tell("home", "tomorrow") == "Tomorrow in Ankara: light rain, between -2 and 6 degrees. The chance of rain is 80 percent."
    with pytest.raises(ToolError):
        w.live_in("Nowhere")


def test_the_morning_works_without_a_city_or_a_song(box, sky):
    box.weather = Weather(types.SimpleNamespace(value={}))
    said = box.call("good_morning", {})
    assert said.startswith("Good morning, sir.") and "which city" in said


# Workshop

def trace(line=7, error="ZeroDivisionError: division by zero", name="scores.py"):
    return f'Traceback (most recent call last):\n  File "C:\\work\\{name}", line {line}, in <module>\n    x\n{error}\n'


@pytest.fixture
def shop():
    said = []
    screen = types.SimpleNamespace(open_windows=lambda: {1}, glance=lambda programs: None)
    w = Workshop(screen, lambda line, title, text: said.append(line))
    w._old = {1}
    return w, said


def test_an_error_is_read():
    assert error_in(trace()) == ("ZeroDivisionError", "scores.py", 7, 1)
    assert error_in('  File "C:\\work\\greet.py", line 1\n    def greet(name)\n                   ^\nSyntaxError: expected \':\'\n') == ("SyntaxError", "greet.py", 1, 1)
    assert error_in("def f():\n    raise ValueError: this is only code") is None
    assert error_in(trace(error="KeyboardInterrupt")) is None


def test_only_new_errors_are_told(shop):
    w, said = shop
    w.check(1, "console", trace())  # was there before
    assert not said
    w.check(1, "console", trace())
    w.check(1, "console", trace() + "> python scores.py\n" + trace())  # the same error a second time
    assert said == ["Sir, your program has stopped with a zero division error in line 7 of scores.py."]
    w.check(1, "console", trace() * 2)
    w.check(2, "new console", trace(3, "IndexError: list index out of range"))
    assert len(said) == 2 and "an index error in line 3" in said[1]


def test_a_cursor_is_not_a_change():
    picture = np.zeros((108, 192), np.int16)
    blink, line = picture.copy(), picture.copy()
    blink[5, 5:7] = 90
    line[20, 5:60] = 90
    assert _alike(picture, blink) and not _alike(picture, line) and not _alike(picture, None)


def test_workshop_on_and_off(shop):
    w, _ = shop
    assert w.start().startswith("Workshop mode is on.") and w.on
    assert "already" in w.start()
    assert w.stop() == "Workshop mode is off." and not w.on


def test_the_offer_explains_what_was_on_the_screen_then(box):
    told, seen = [], []
    box.announce = told.append
    box.workshop._stop = threading.Event()
    box.checker = types.SimpleNamespace(check_this=lambda s: seen.append(s) or "Divide by one.", fix_question=lambda: None)
    box._trouble("Sir, your program has stopped with an error.", "console", "the text")
    assert told[0]().endswith("Shall I take a look?")
    assert box.gate.take().action() == "Divide by one." and seen == [("console", "the text")]


# Voices

def voice(who, seconds=2.0):
    """A stand-in for speech: the loudness of the first sample says who speaks."""
    return np.full(int(16000 * seconds), who, np.float32)


def embed(audio):
    return np.eye(8, dtype=np.float32)[int(round(audio[0] * 10))] + 0.05


@pytest.fixture
def owner(tmp_path):
    return Owner(Store("voice", {}, tmp_path), embed)


def teach(owner):
    lesson = Lesson(owner, "en")
    return [lesson.hear(s, voice(0.2)) for s in SENTENCES["en"]]


def test_the_lesson(owner):
    assert teach(owner) == ["next"] * 4 + ["done"]
    assert owner.known and owner.is_speaking(voice(0.2)) and not owner.is_speaking(voice(0.5))
    owner.forget()
    assert not owner.known


def test_the_lesson_wants_the_right_words_and_one_voice(owner):
    lesson = Lesson(owner, "en")
    assert lesson.hear("something else entirely", voice(0.2)) == "again"
    assert lesson.hear(SENTENCES["en"][0], voice(0.2, 0.4)) == "again"
    assert [lesson.hear(s, voice(0.1 * i)) for i, s in enumerate(SENTENCES["en"], 1)][-1] == "failed"
    assert not owner.known


@pytest.fixture
def engine(box, owner):
    said = []
    tts = types.SimpleNamespace(stream=lambda text, lang: said.append(text) or [np.zeros(10, np.float32)])
    speaker = types.SimpleNamespace(busy=False, music_ahead=0, queued=0, played=0, duck=lambda on: None, stop=lambda: None, play=lambda a, r: None)
    e = Engine(Settings(), None, speaker, None, None, tts, box, None, lambda *_: None)
    e.owner = owner
    e.said = said

    def hear(text, who, awake=False):
        from app.assistant.engine import Turn

        said.clear()
        words = Future()
        words.set_result(text)
        e._understand(Turn(), words, awake, voice(who))
        return " ".join(said)

    e.hear = hear
    return e


def test_strangers_are_turned_away(engine):
    assert "It is" in engine.hear("Hey Luke, what time is it?", 0.5)  # nobody is known yet
    teach(engine.owner)
    assert "don't recognise that voice" in engine.hear("Hey Luke, what time is it?", 0.5)
    assert engine.hear("Hey Luke, what time is it?", 0.5) == ""  # said once, that is enough
    assert engine.hear("What time is it?", 0.5, awake=True) == ""
    assert "It is" in engine.hear("Hey Luke, what time is it?", 0.2)
    engine.settings.only_me = False
    assert "It is" in engine.hear("Hey Luke, what time is it?", 0.5)


def test_a_stranger_cannot_say_yes(engine):
    teach(engine.owner)
    done = []
    engine.tools.gate.ask("Shall I restart?", lambda: done.append(1) or "Restarting.")
    engine.hear("Yes.", 0.5, awake=True)
    assert not done and engine.tools.gate.pending
    engine.hear("Yes.", 0.2, awake=True)
    assert done


def test_the_lesson_by_voice(engine):
    assert SENTENCES["en"][0] in engine.hear("Hey Luke, learn my voice.", 0.2)
    for sentence in SENTENCES["en"][1:]:
        assert sentence in engine.hear(engine._lesson.sentence, 0.2, awake=True)
    assert "I know your voice now" in engine.hear(engine._lesson.sentence, 0.2, awake=True)
    assert engine._lesson is None and engine.owner.known
    assert engine.hear("Hey Luke, listen to everyone.", 0.2) and engine.settings.only_me is False
