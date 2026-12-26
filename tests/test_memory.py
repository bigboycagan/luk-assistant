"""What LUK keeps about the user."""
import json

import pytest

from app.memory.memory import Memory
from app.memory.store import Store
from app.tools.base import ToolError


@pytest.fixture
def folder(tmp_path):
    return tmp_path


def memory(folder):
    return Memory(Store("memory", {"name": "", "address": "", "items": [], "talks": []}, folder), Store("unread", [], folder))


def test_remember_recall_forget_and_survive_a_restart(folder):
    m = memory(folder)
    m.remember("that I like my tea black.")
    m.remember("My name is Alex")
    m = memory(folder)
    assert m.name == "Alex" and "Alex" in m.prompt()
    assert "you like your tea black" in m.recall() and "your name is Alex" in m.recall()
    assert "tea" in m.relevant("Which tea should I buy?") and "tea" not in m.relevant("What time is it in Tokyo?")
    with pytest.raises(ToolError):
        m.remember("my password is 1234")
    assert "tea" in m.forget("about the tea") and "tea" not in m.recall()
    with pytest.raises(ToolError):
        m.forget("the submarine")
    assert m.forget_question("everything") and not m.forget_question("tea")
    m.forget("everything")
    assert memory(folder).recall().startswith("I know nothing")


def test_how_to_address(folder):
    m = memory(folder)
    m.remember("call me boss")
    assert m.address == "boss" and "boss" in m.prompt()
    m.remember("call me sir")
    assert m.address == ""


def test_tasks(folder):
    m = memory(folder)
    m.add_task("renew the thermal paste")
    assert "thermal" in m.list_tasks()
    assert "last one" in m.finish_task("the thermal paste")
    assert m.tasks == []


def test_learning_keeps_only_what_the_user_said(folder):
    m = memory(folder)
    m.heard("user", "I'm building a space game in Roblox and I need a name for it")
    m.heard("assistant", "How about Silver Orbit?")
    m.heard("user", "Nice, that sounds good to me")
    told = []

    def qwen(rules, text, schema):
        told.append(text)
        return json.dumps({"summary": "The user wanted a name for a space game.", "facts": [
            "The user is building a space game in Roblox", "The user lives in a castle near Paris"]})

    assert m.learn(qwen)
    texts = [i["text"] for i in m.items]
    assert len(texts) == 1 and "space" in texts[0]
    assert "name for a space game" in m.recall_talks("last")
    assert not m.worth_reading  # read once only


def test_learning_waits_when_the_user_speaks(folder):
    m = memory(folder)
    m.heard("user", "I'm building a space game in Roblox and I need a name for it")
    m.heard("user", "Nice, that sounds good to me")
    assert not m.learn(lambda *_: "")
    assert m.worth_reading


def test_no_invented_past(folder):
    m = memory(folder)
    assert "holds nothing" in m.relevant("Do you remember what I told you about my car?")
    assert "no record" in m.recall_talks("yesterday")


def test_edit_and_delete(folder):
    m = memory(folder)
    m.remember("I like tea")
    m.edit(m.items[0], "I like coffee")
    assert m.items[0]["text"] == "I like coffee"
    m.delete(m.items[0])
    assert m.items == []
