"""Reminders, memory, modes, warnings and what LUK says by itself."""
import datetime as dt
import time
from types import SimpleNamespace

import pytest

from app.assistant.watch import Watch
from app.configuration.settings import Settings
from app.memory.store import Store
from app.tools.base import ToolError
from app.tools.modes import Modes
from app.tools.reminders import Reminders, when
from app.tools.router import route
from app.tools.toolbox import Toolbox

NOW = dt.datetime(2026, 12, 26, 15, 0)


@pytest.fixture(scope="module")
def box():
    return Toolbox(Settings(), SimpleNamespace(stop_music=lambda: None, music_ahead=0))


@pytest.mark.parametrize("text,moment,rest", [
    ("remind me in 20 minutes to check the oven", NOW + dt.timedelta(minutes=20), "remind me to check the oven"),
    ("remind me to call Ali in an hour and a half", NOW + dt.timedelta(minutes=90), "remind me to call Ali"),
    ("remind me in half an hour to stretch", NOW + dt.timedelta(minutes=30), "remind me to stretch"),
    ("set a timer for 1 hour 30 minutes", NOW + dt.timedelta(minutes=90), "set a timer"),
    ("set a five minute timer", NOW + dt.timedelta(minutes=5), "set a  timer"),
    ("remind me at 5 to eat", NOW.replace(hour=17), "remind me to eat"),
    ("remind me at 5:30 p.m. to eat", NOW.replace(hour=17, minute=30), "remind me to eat"),
    ("remind me tomorrow at 9 am to train", NOW.replace(hour=9) + dt.timedelta(days=1), "remind me to train"),
    ("remind me at 9 am to train", NOW.replace(hour=9) + dt.timedelta(days=1), "remind me to train"),
])
def test_times(text, moment, rest):
    assert when(text, NOW) == (moment, rest)


def test_reminder_is_told_and_removed(tmp_path):
    told = []
    r = Reminders(told.append, Store("reminders", [], tmp_path))
    assert "check the oven" in r.add("remind me in 1 second to check the oven")
    assert "Timer set" in r.add("set a timer for 10 minutes")
    with pytest.raises(ToolError):
        r.add("remind me to breathe")
    r.start()
    time.sleep(2.5)
    r.stop()
    assert [line() for line in told] == ["Sir, a reminder: check the oven."]
    assert len(Store("reminders", [], tmp_path).value) == 1  # the timer is on disk
    assert r.cancel("timer") == "Cancelled."


def test_missed_reminder_is_told_later(tmp_path):
    told = []
    store = Store("reminders", [], tmp_path)
    store.set([{"at": (dt.datetime.now() - dt.timedelta(hours=1)).isoformat(), "what": "call Ali", "timer": False}])
    r = Reminders(told.append, store)
    r.start()
    time.sleep(0.5)
    r.stop()
    assert told[0]().startswith("While I was away")


def test_modes(box, tmp_path):
    ran = []
    fake = SimpleNamespace(favourites=box.favourites, media=box.media, apps=box.apps, files=box.files, web=box.web, music=box.music, modes=box.modes, is_known_folder=box.is_known_folder,
                           gate=SimpleNamespace(pending=None), call=lambda name, args: ran.append((name, args)) or "Done.")
    m = Modes(fake, Store("modes", {}, tmp_path))
    assert "2 things" in m.save("study", "open Chrome and set the volume to 20 percent")
    assert m.start("study") == "Study mode is on."
    assert [name for name, _ in ran] == ["open_app", "change_volume"]
    with pytest.raises(ToolError):
        m.save("odd", "open Chrome and dance the tango")


@pytest.mark.parametrize("said,tool", [
    ("Remind me in 20 minutes to check the oven.", "set_reminder"), ("Set a timer for 5 minutes.", "set_reminder"),
    ("What are my reminders?", "list_reminders"), ("Cancel my timer.", "cancel_reminder"), ("Delete all reminders.", "cancel_reminder"),
    ("Remember that I like dark themes.", "remember"), ("What do you know about me?", "recall"), ("Forget everything.", "forget"),
    ("Work mode.", "start_mode"), ("Activate game mode.", "start_mode"), ("When I say study mode, open Chrome and mute the sound.", "save_mode"),
    ("Create a study mode that opens Chrome.", "save_mode"), ("Give me a status report.", "briefing"), ("Free the graphics card.", "free_gpu"),
])
def test_routes(box, said, tool):
    assert (route(said, box) or ("",))[0] == tool


def test_warnings_come_once_and_only_when_due():
    told = []
    w = Watch(told.append, Settings(hot=85, low_battery=20))
    w.check(90, 50, True, 100)
    assert not told  # one hot reading is not enough
    for _ in range(4):
        w.check(90, 15, False, 100)
    assert len(told) == 2 and "90 degrees" in told[1]() + told[0]()
    w.check(60, 100, True, 3)
    assert len(told) == 3


def test_schemas_fit_the_request(box):
    names = {t["function"]["name"] for t in box.schemas("click the subscribe button")}
    assert "click" in names and "set_reminder" not in names
    assert len(box.schemas("open Steam")) < 15
