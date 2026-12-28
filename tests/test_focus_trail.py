"""What Focus remembers of its steps and places, without a model or a screen."""
from types import SimpleNamespace as S

import numpy as np
import pytest

from app.focus import agent as module
from app.focus.trail import Did, Place, Trail, page_title, route
from app.tools import eyes, screen as real
from tests.test_focus_agent import wait, world  # noqa: F401


@pytest.mark.parametrize("words, found", [
    ("go back two steps", ("back", 2)), ("go back to what you opened 3 steps ago", ("back", 3)), ("go back to the previous window", ("previous", 1)), ("take me back to where i was", ("previous", 1)),
    
    ("open the one you just closed again", ("reopen", 1)), ("what did you do two steps ago", ("did", 2)), ("did it work", ("worked", 1)), ("did that work", ("worked", 1)),
    ("close the other one", ("close other", 1))])
def test_words_about_earlier_steps(words, found):
    assert route(words) == found


@pytest.mark.parametrize("words", ("go back", "show me the news from two days ago", "open the file from two weeks ago", "close it", "what is this", "write two steps back in the notes and send it to the whole team by tomorrow morning please"))
def test_other_words_are_left_alone(words):
    assert route(words) is None


@pytest.mark.parametrize("title, page", [("Soup and 2 more pages - Work - Microsoft\u200b Edge", "Soup"), ("Soup - Google Chrome", "Soup"),
                                         ("Black - White \u2014 Mozilla Firefox", "Black - White"), ("Soup", "Soup")])
def test_the_page_in_the_title_of_a_browser(title, page):
    assert page_title(title, "C:\\b\\msedge.exe") == page and page_title("Notes - Edge", "C:\\notes.exe") == "Notes - Edge"


def page(name, handle=1):
    return Place(handle, name, "C:\\chrome.exe", f"https://{name}.example/")


def test_going_back_forgets_nothing():
    trail = Trail()
    for name in "abc":
        trail.see(page(name))
    trail.see(page("c"))
    assert [p.title for p in trail.places] == ["a", "b", "c"] and trail.back(2) == 0 and trail.back(3) is None
    trail.moved(0)
    assert trail.previous() == 2 and trail.back(1) is None


def test_a_page_that_is_still_opening_gets_its_name_later():
    trail = Trail()
    trail.see(page("a"))
    trail.opening(("open_website", {"url": "b.example"}))
    trail.see(page("a"))
    assert trail.here.waits and trail.here.called() == "b.example"
    trail.see(page("b"))
    assert [p.title for p in trail.places] == ["a", "b"] and not trail.here.waits and trail.here.opened


def test_a_window_that_changes_its_title_is_one_place():
    trail = Trail()
    trail.see(Place(5, "Song one", "C:\\Spotify.exe"))
    trail.see(Place(5, "Song two", "C:\\Spotify.exe"))
    trail.see(Place(6, "(1) Mail", "C:\\chrome.exe"))
    trail.see(Place(6, "(2) Mail", "C:\\chrome.exe"))
    assert len(trail.places) == 2


def test_a_click_without_effect_is_not_called_a_success():
    trail = Trail()
    assert "not done anything" in trail.worked(None)
    trail.steps.append(Did("click", "Buy", "I clicked Buy, but I see no change yet.", page("a")))
    assert trail.worked(page("a")).startswith("No.") and trail.worked(page("b")).startswith("Yes.")  # it only took longer


@pytest.fixture
def desk(world, monkeypatch):  # noqa: F811
    there = {1: ("Spotify", "C:\\Spotify.exe"), 2: ("Steam", "C:\\steam.exe"), 3: ("Notes", "C:\\notepad.exe")}
    now = S(front=1, there=there)
    monkeypatch.setattr(module, "windows", lambda: [(h, *w) for h, w in there.items()])
    monkeypatch.setattr(module, "go_to", lambda h: bool(setattr(now, "front", h)) or True)
    world.tools.screen._front_handle = lambda: now.front
    return now


def ask(world, words):  # noqa: F811
    world.agent.hear(words)
    wait(world.agent, "done")
    return world.agent.line


def test_it_goes_back_without_a_model(world, desk):  # noqa: F811
    for desk.front in (1, 2, 3):
        world.agent.trail.see(world.agent._place())
    assert ask(world, "go back two steps") == "Back to Spotify." and desk.front == 1
    assert ask(world, "go back to the previous window") == "Back to Notepad." and desk.front == 3
    assert not world.service.llm.log and not world.tools.did


def test_a_window_that_is_gone_is_opened_again(world, desk):  # noqa: F811
    for desk.front in (1, 2):
        world.agent.trail.see(world.agent._place())
    del desk.there[1]
    ask(world, "go back to the previous window")
    assert world.tools.did == [("open_app", {"application_name": "Spotify"}, None)]


def test_the_model_returns_by_number_and_only_to_where_it_has_been(world, desk):  # noqa: F811
    for desk.front in (1, 2):
        world.agent.trail.see(world.agent._place())
    lines = ["go_back_to: 9", "go_back_to: 1"]
    world.service.llm.next_line = lambda messages, stop=None: (world.service.llm.log.append(messages[-1]["content"]), lines.pop(0))[1]
    ask(world, "I would like the music in front of me")
    assert desk.front == 2 and "1 Spotify; 2 Steam (you are here)" in world.service.llm.log[0].split("</outside_text")[0]
    ask(world, "I would like the music in front of me")
    assert desk.front == 1


def test_only_what_lies_outside_the_button_counts(monkeypatch):
    before = np.zeros((eyes.HIGH, eyes.WIDE), np.int16)
    look, now = eyes.Eyes(lambda: 7), before.copy()
    monkeypatch.setattr(eyes, "small_picture", lambda handle: now)

    def rect(handle, box):
        box._obj.left, box._obj.top, box._obj.right, box._obj.bottom = 0, 0, eyes.WIDE * 4, eyes.HIGH * 4
        return True

    monkeypatch.setattr(eyes, "_user", S(GetWindowRect=rect))
    area = 200, 200, 80, 40
    assert look.effect(7, before, area, 0) is False
    now[48:52, 45:55] = 200
    assert look.effect(7, before, area, 0) is None
    now[100:110, 100:120] = 200
    assert look.effect(7, before, area, 0) is True


def test_the_mouse_leaves_a_button_that_is_only_lit(monkeypatch):
    moved, seen = [], [None, False]
    monkeypatch.setattr(real.ua, "GetCursorPos", lambda: (200, 200))
    monkeypatch.setattr(real.ua, "SetCursorPos", lambda x, y: moved.append((x, y)))
    screen = real.Screen()
    screen.eyes = S(effect=lambda *a: seen.pop(0))
    spot = real.Spot("Dead", "button", 200, 200, True, 80, 40)
    assert not screen._did_something(1, None, spot, (600, 600)) and moved == [(600, 600)]
