"""Remarks about true things, habits, protocols and corrections."""
import datetime as dt
import random

import pytest

from app.configuration.settings import Settings
from app.memory.personal import Personal, mood
from app.memory.store import Store
from app.tools import router
from app.tools.modes import Modes
from app.tools.toolbox import Toolbox

NOON = dt.datetime(2026, 5, 20, 12, 0)


def person(tmp_path):
    return Personal(Store("personal", {}, tmp_path), random.Random(1))


def test_a_remark_needs_something_that_happened(tmp_path):
    me = person(tmp_path)
    assert me.tease("en", always=True) == ""
    for _ in range(3):
        me.did("open_app", {"application_name": "Blender"}, NOON)
    line = me.tease("en", always=True)
    assert "Blender" in line and "3" in line or "once more" in line
    assert me.tease("en", always=True) == ""  # once is enough
    assert Personal(Store("personal", {}, tmp_path))._get("said", []) != []


def test_no_teasing_in_a_bad_moment_and_not_too_often(tmp_path):
    me = person(tmp_path)
    for text in ("my dog died, open Blender", "I am so tired, open Blender", "open the damn thing"):
        for _ in range(3):
            me.did("open_app", {"application_name": "Blender"}, NOON)
        assert me.tease("en", text, always=True) == ""
    said = 0
    for _ in range(40):
        me.did("open_app", {"application_name": "Blender"}, NOON)
        said += bool(me.tease("en"))
    assert said == 1  # then it is quiet for a while


@pytest.mark.parametrize("text, tone", [("I feel sad today", "sad"), ("I am exhausted today", "tired"), ("this is so annoying", "cross"), ("it works, finally", "glad"), ("what is a black hole", "")])
def test_mood(text, tone):
    assert mood(text) == tone


def test_habits_are_learned_offered_once_and_deleted(tmp_path):
    me = person(tmp_path)
    for day in range(1, 6):
        me.did("open_app", {"application_name": "Steam"}, NOON.replace(hour=20, minute=day) - dt.timedelta(days=day))
        me.did("open_app", {"application_name": "Paint"}, NOON.replace(hour=3 * day) - dt.timedelta(days=day))
    assert [h["what"] for h in me.habits] == ["Steam"]
    evening = NOON.replace(hour=20, minute=10)
    assert me.offer(NOON) is None
    assert me.call_for(me.offer(evening)) == ("open_app", {"application_name": "Steam"})
    assert me.offer(evening) is None
    me.forget_habit("Steam")
    assert not me.habits
    me.did("open_app", {"application_name": "Steam"}, evening)
    assert not me._get("uses", []) or all(u["what"] != "Steam" for u in me._get("uses", []))


def test_protocols(tmp_path, monkeypatch):
    box = Toolbox(Settings(), None)
    box.modes = Modes(box, Store("modes", {}, tmp_path))
    ran = []
    real = box.call
    monkeypatch.setattr(box, "call", lambda name, args: ran.append((name, args)) or ("Done." if name not in ("save_mode", "start_mode") else real(name, args)))
    tool, args = router.route("Create a protocol called house party: set the volume to 80 percent and say let's make some noise", box)
    assert tool == "save_mode" and args["name"] == "house party"
    assert box.modes.save(**args).startswith("Saved")
    for said in ("Start the house party protocol", "house party", "Initiate house party protocol"):
        assert router.route(said, box) == ("start_mode", {"name": "house party"}), said
    assert box.modes.start("house party") == "let's make some noise." and ran == [("change_volume", {"level": "80"})]
    assert router.route("Delete the house party protocol", box) == ("forget_mode", {"name": "house party"})
    box.modes.delete("house party")
    assert "house party" not in box.modes.names


@pytest.mark.parametrize("said, words", [("Don't do that again", router), ("Never do that again", router)])
def test_corrections(said, words):
    assert words.route(said, Toolbox(Settings(), None)) == ("never_again", {})
