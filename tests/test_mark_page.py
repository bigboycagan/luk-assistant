"""Mark's page: what it groups, asks and sends. Run without a visible window."""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from app.configuration.settings import Settings  # noqa: E402
from app.security.outside import Question
from app.interface import coworker_page, look, panel, parts  # noqa: E402
from app.interface.words import WORDS, words  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Desk(SimpleNamespace):
    def __init__(self, tmp: Path, **more):
        self.calls = []
        note = lambda name: lambda *a: self.calls.append((name, *a))  # noqa: E731
        super().__init__(**{**dict(on=True, ready=True, state="waiting", speed=0.0, folder=tmp, place=tmp, full_access=False, question="", result=None, expected_load=10.0, unfinished={}, plan=[], done=set(),
                                   lines=[], recent_projects=lambda: [{"folder": str(tmp), "name": tmp.name, "task": "a page"}], say=note("say"), start=note("start"), switch=note("switch"), answer=note("answer"), pause=note("pause"),
                                   finish=note("finish"), open_result=note("open"), show_folder=note("folder"), resume=note("resume")), **more})


def page_of(desk):
    shell = SimpleNamespace(service=SimpleNamespace(desk=desk, settings=Settings()), open_panel=lambda page: None)
    page = coworker_page.CoworkerPage(shell, words("en"))
    page.resize(panel.WIDE, panel.PAGE + panel.ROW)
    return page


def kinds(page):
    return [b[0] for b in page._blocks]


def test_steps_fold_into_one_line_and_the_result_is_one_card(app, tmp_path):
    desk = Desk(tmp_path, lines=[["you", "go"], ["tool", "read_file a.py"], ["tool", "edit_file a.py"], ["tool", "mark_done 1"], ["luk", "Done."], ["made", "A page"], ["use", "Open it"], ["untested", "Safari"]])
    page = page_of(desk)
    assert kinds(page) == ["you", "steps", "mark", "result"]
    assert page._blocks[1][2].fold.left == "2 steps"
    assert "Safari" in page._blocks[3][2].untested.text()


def test_only_what_changed_is_drawn_again(app, tmp_path):
    desk = Desk(tmp_path, lines=[["you", "go"], ["luk", "one"]])
    page = page_of(desk)
    first = [b[2] for b in page._blocks]
    desk.lines[-1][1] += " two\n```py\nx = 1"
    page.renew()
    assert [b[2] for b in page._blocks] == first
    assert [p[0] for p in first[1]._parts] == ["words", "code"]
    desk.lines = [["luk", "other"]]
    page.renew()
    assert kinds(page) == ["mark"]


def test_a_model_cannot_write_markup_into_the_page(app):
    assert "<img" not in parts.rich('<img src="file:///c:/x"> **hi**') and "<b>hi</b>" in parts.rich("**hi**")
    steps = parts.Steps("{} steps", lambda: None)
    steps.set((("Read", "<img src=x>"), ("Read", "b")))
    assert "<img" not in steps._list.text()


def test_a_command_is_shown_whole_with_its_risk(app, tmp_path):
    desk = Desk(tmp_path, state="asking", question=Question("Mark wants to run a command in x.", "git push origin main\ndel all.txt", "sends code to a remote repository", "README.md"))
    card = page_of(desk).permission
    assert card.command.text() == "git push origin main\ndel all.txt" and "README.md" in card.source.text() and "remote repository" in card.risk.text()
    card.no.click()
    card.yes.click()
    assert desk.calls == [("answer", False), ("answer", True)]
    card.ask("May I delete a.txt?")
    assert card.head.text() == "May I delete a.txt?" and card.shelf.isHidden()


def test_sending_starts_or_continues_and_stops(app, tmp_path):
    desk = Desk(tmp_path)
    page = page_of(desk)
    page.input.setPlainText("go on")
    page._send()
    desk.state = "working"
    page.renew()
    page.send.click()
    desk.on, desk.state = False, "off"
    page._pick(tmp_path)
    page.input.setPlainText("build it")
    page._send()
    assert [c[:2] for c in desk.calls] == [("say", "go on"), ("pause",), ("switch", "build it")] and desk.calls[-1][2] == tmp_path


def test_without_a_desk_it_waits(app):
    page = page_of(None)
    assert not page.input.isEnabled() and page.lock.isHidden()


def test_every_risk_and_skill_has_words(app):
    from app.coworker.skills import Skills

    for language in WORDS:
        w = WORDS[language]
        assert all(s.name in w["skill_lines"] for s in Skills().all() if s.builtin)
        assert set(w["tools"]) == set(WORDS["en"]["tools"])


def test_it_fills_the_screen_and_comes_back(app, tmp_path):
    shell = SimpleNamespace(service=SimpleNamespace(desk=Desk(tmp_path), settings=Settings(), loading=[], listening=True, mic_problem="", levels=lambda: (0, 0), interrupt=lambda: None),
                            state="listening", user="", reply="", question="", problem="", notice="", open_panel=lambda page: None)
    glass = panel.Panel(shell)
    glass.is_open = True
    glass.enlarge(True)
    assert not glass.large  # only Mark's page can
    glass.show_page("coworker")
    glass.enlarge()
    assert glass.large
    glass._grown.value = 1.0
    glass._lay()
    assert glass._body.width() > panel.WIDE and glass._second.width() == glass._body.width()
    glass._escape()
    assert not glass.large and glass.page == "coworker"
    glass._grown.value = 0.0
    glass._lay()
    assert glass._second.width() == panel.WIDE
    glass._timer.stop()
    look.ink = look.WHITE
    assert isinstance(glass, QWidget)


def test_the_gold_follows_the_loading_and_draws_back(app, monkeypatch):
    """Midas: blue at first, gold as far as the loading is, whole only when Mark is ready, and blue again on the way back to LUK."""
    from types import SimpleNamespace

    from app.interface import coworker_page as module

    clock = [100.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    desk = SimpleNamespace(state="planning", expected_load=10.0, expected_return=5.0)
    page = SimpleNamespace(desk=desk, mark=module.Orb(38), _swap="", _loading_since=None, _tell_name=lambda: None)
    page.mark.mode = "mark"

    def run(state, seconds):
        desk.state = state
        for _ in range(round(seconds / 0.016)):
            clock[0] += 0.016
            module.CoworkerPage._pulse(page)
            assert -0.001 <= page.mark.morph <= 1.001
        return page.mark.morph

    assert run("planning", 2) < 0.01
    half = run("loading", 5)
    assert 0.3 < half < 0.5 and half < run("loading", 4) < 0.8
    assert run("loading", 60) < 0.89  # late, and still not whole
    assert run("waiting", 2) > 0.995
    assert run("returning", 30) < 0.05
    assert run("off", 5) < 0.05
