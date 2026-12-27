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
                                   lines=[], choices=[], put_back="", points=lambda: [], has_plus=lambda folder: False, set_plus=note("plus"), plan_first=False, worked=0.0, now="", ended="", room=lambda: (10, 100, 10), changed_files=lambda: [], find_files=lambda words, folder=None: [], undo_file=note("undo"), attach=lambda text, paths, folder, new: self.calls.append(("attach", text, paths, folder, new)) or (text + "!", folder or tmp), visit=note("visit"), command=lambda *a: self.calls.append(("command", *a)) or True, recent_projects=lambda: [{"folder": str(tmp), "name": tmp.name, "task": "a page"}], say=note("say"), start=note("start"), switch=note("switch"), answer=note("answer"), pause=note("pause"),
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
    assert [c[:2] for c in desk.calls if c[0] != "visit"] == [("say", "go on"), ("pause",), ("switch", "build it")] and desk.calls[-1][2] == tmp_path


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


def test_commands_are_offered_while_one_is_typed(app, tmp_path):
    desk = Desk(tmp_path)
    page = page_of(desk)
    page.input.setPlainText("/re")
    page.input.moveCursor(page.input.textCursor().MoveOperation.End)  # as after typing
    assert page.commands.isVisibleTo(page) and page.commands._now == ["review", "rewind", "remember"]
    assert page.input.tabbed() and page.input.toPlainText() == "/review "
    assert not page.commands.isVisibleTo(page)
    page._send()
    assert desk.calls == [("command", "/review", None, False)]
    page.input.setPlainText("go on")
    page._send()
    assert desk.calls[-1] == ("say", "go on")


def test_answers_to_press_and_a_message_that_comes_back(app, tmp_path):
    desk = Desk(tmp_path, choices=["Blue", "Red & white"], put_back="make it blue")
    page = page_of(desk)
    assert page.input.toPlainText() == "make it blue" and desk.put_back == ""
    page.choices.buttons[1].click()
    assert desk.calls == [("say", "Red & white")]
    desk.choices = []
    page.renew()
    assert not page.choices.isVisibleTo(page)


@pytest.mark.parametrize("lang", ("en",))
def test_each_answer_of_a_command_has_words(app, lang):
    import re

    from app.coworker.commands import ALL

    code = "".join((Path("app/coworker") / f).read_text(encoding="utf-8") for f in ("commands.py", "extras.py", "desk.py"))
    keys = {k for call in re.findall(r"(?<!log)\.info\(([^\n]+)", code) for k in re.findall(r'"([a-z_]+)"', call)} - {"edit", "finish"}
    assert keys == set(WORDS[lang]["info"]) and set(ALL) == set(WORDS[lang]["commands"])
    holes = lambda text: text.replace("{{", "").count("{}")  # noqa: E731
    assert all(holes(WORDS["en"]["info"][k]) == holes(v) for k, v in WORDS[lang]["info"].items())


def test_an_earlier_project_goes_on_with_its_talk(app, tmp_path):
    desk = Desk(tmp_path, on=False, state="off")
    desk.visit = lambda folder: desk.lines.append(["you", "earlier"])
    page = page_of(desk)
    page._pick(tmp_path)
    assert kinds(page) == ["you"]
    page.input.setPlainText("and now?")
    page._send()
    assert desk.calls[-1] == ("switch", "and now?", tmp_path)


def test_files_go_with_the_message(app, tmp_path):
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QImage

    file = tmp_path / "plan.pdf"
    file.write_bytes(b"x")
    desk = Desk(tmp_path, lines=[["you", "go"]])
    page = page_of(desk)
    dropped, picture, words, long = QMimeData(), QMimeData(), QMimeData(), QMimeData()
    dropped.setUrls([QUrl.fromLocalFile(str(file))])
    picture.setImageData(QImage(40, 30, QImage.Format.Format_RGB32))
    words.setText("hello")
    long.setText("x" * 5000)
    for data in (dropped, picture, words, long):
        page.input.insertFromMimeData(data)
    names = [p.name for p in page.tray.paths]
    assert names == ["plan.pdf", "picture-1.png", "pasted-2.txt"] and page.input.toPlainText() == "hello"
    pasted = page.tray.paths[1]
    page._send()
    assert desk.calls[-2][:2] == ("attach", "hello") and len(desk.calls[-2][2]) == 3 and desk.calls[-1] == ("say", "hello!")
    assert not page.tray.paths and not pasted.exists() and file.exists()


def test_an_attachment_that_is_refused_loses_nothing(app, tmp_path):
    file = tmp_path / "a.txt"
    file.write_text("x")
    page = page_of(Desk(tmp_path, attach=lambda *a: None))
    page._given([file])
    page.input.setPlainText("look")
    page._send()
    assert page.tray.paths == [file] and page.input.toPlainText() == "look"


def test_a_name_after_the_at_sign(app, tmp_path):
    desk = Desk(tmp_path, find_files=lambda words, folder=None: ["app/main.py"] if "main".startswith(words) else [])
    page = page_of(desk)
    page.input.setPlainText("look at @ma")
    page.input.moveCursor(coworker_page.QTextCursor.MoveOperation.End)
    assert page.commands.isVisibleTo(page) and page.commands.take()
    assert page.input.toPlainText() == "look at @app/main.py " and not page.commands.isVisibleTo(page)
    page.input.setPlainText("me@example")
    assert not page.commands.isVisibleTo(page)


def test_an_earlier_message_is_changed_and_sent_again(app, tmp_path):
    desk = Desk(tmp_path, lines=[["you", "go"], ["luk", "a"], ["you", "go"], ["luk", "b"], ["you", "stop\x1fa.png"]], points=lambda: [{"said": "go", "at": 0}, {"said": "go", "at": 0}, {"said": "stop", "at": 0}])
    page = page_of(desk)
    bubbles = [b[2] for b in page._blocks if b[0] == "you"]
    for bubble, number in zip(bubbles, (1, 2, 3)):
        page._edit(bubble)
        assert desk.calls[-1][:2] == ("command", f"/rewind {number}")
    assert bubbles[2].text.text() == "stop\n[a.png]"


def test_keys_of_the_box(app, tmp_path):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    desk = Desk(tmp_path, state="working", lines=[["you", "one"], ["you", "two"]])
    page = page_of(desk)
    press = lambda key: page.input.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))  # noqa: E731
    seen = []
    for key in (Qt.Key.Key_Up, Qt.Key.Key_Up, Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Down):
        press(key)
        seen.append(page.input.toPlainText())
    assert seen == ["two", "one", "one", "two", ""]
    press(Qt.Key.Key_Backtab)
    assert desk.calls[-1] == ("command", "/plan")
    assert page.escape() and desk.calls[-1] == ("pause",)
    desk.state = "waiting"
    assert not page.escape()


def test_words_are_found_in_the_talk(app, tmp_path):
    page = page_of(Desk(tmp_path, lines=[["you", "a red boat"], ["luk", "The **red** one & the blue one"], ["luk", "Done"]]))
    page.search(True)
    page.wanted.setText("red")
    assert page.found.text() == "2/2"
    page._look_for()
    assert page.found.text() == "1/2"
    page.wanted.setText("green")
    assert page.found.text() == "Not found"


def test_what_mark_changed_is_shown_and_taken_back(app, tmp_path):
    diff = "--- a.py\n+++ a.py\n@@ -1 +1 @@\n-old <b>\n+new"
    desk = Desk(tmp_path, lines=[["you", "go"]], changed_files=lambda: [("a.py", "changed", diff), ("b.png", "new", "")])
    page = page_of(desk)
    page.show_changes(True)
    assert page.changed.isVisibleTo(page) and not page.scroll.isVisibleTo(page) and "+1" in page.changed.files[0].fold.right
    page.changed.files[0]._turn()
    assert "&lt;b&gt;" in page.changed.files[0]._text.text()
    page.changed.files[0].undo.click()
    assert desk.calls[-1] == ("undo", "a.py")
    assert page.escape() and page.scroll.isVisibleTo(page)


def test_how_long_mark_works_and_what_it_does(app, tmp_path):
    from app.interface.attached import span
    from app.interface.words import words

    desk = Desk(tmp_path, state="working", lines=[["you", "go"]], worked=252.4, now="write_file css/style.css")
    page = page_of(desk)
    row = page.activity
    seen = lambda: (page.renew(), (row.time, row.what))[1]  # noqa: E731
    assert seen() == ("4 min 12 s", "Writing style.css") and row.isVisibleTo(page)
    desk.now = "write_file"
    assert seen()[1] == "Writing a file"
    desk.now = "think"
    assert seen()[1] == "Thinking"
    desk.state = "asking"
    assert seen() == ("4 min 12 s", "Waiting for your permission")
    desk.state = "waiting"
    assert seen() == ("4 min 12 s", "Waiting for your answer")
    desk.ended = "done"
    assert seen() == ("", "Done in 4 min 12 s")
    forms = words("en")["cw_span"]
    assert [span(s, forms) for s in (0, 59.9, 60, 3900)] == ["0 s", "59 s", "1 min 0 s", "1 h 5 min"]


def test_full_plus_needs_the_warning_and_the_tick(app, tmp_path):
    desk = Desk(tmp_path, lines=[["you", "go"]])
    page = page_of(desk)
    page.plus.click()
    assert page.warning.isVisibleTo(page) and not page.warning.yes.isEnabled() and not desk.calls
    assert page.escape() and not page.warning.isVisibleTo(page)
    page.plus.click()
    page.warning.sure.setChecked(True)
    page.warning.yes.click()
    assert desk.calls == [("plus", tmp_path)]
    desk.has_plus = lambda folder: True
    page.renew()
    assert page.plus.on
    page.plus.click()
    assert desk.calls[-1] == ("plus", None)
    page._pick(None)
    assert not page.plus.isVisibleTo(page)  # a new project has none


def test_a_new_plan_shows_itself(app, tmp_path):
    desk = Desk(tmp_path, lines=[["you", "go"]], plan=["Write", "Test"])
    page = page_of(desk)
    assert page.plan.reveal.open and page.plan.fold.left == "0/2"
    desk.done = {1}
    page.renew()
    assert page.plan.fold.left == "1/2"
