"""Mark answers while it works, thinks a project through first, tries out its own pages, and does not hand over what nobody looked at."""
import threading
import time

import pytest

import app.coworker.desk as desks
from app.coworker import browser, progress
from app.coworker.server import Reply
from app.coworker.workspace import Refused, Workspace
from tests.test_coworker import at_work, until


@pytest.mark.parametrize("text", ["what are you doing?", "how far are you", "are you done yet?", "status", "hey mark, how's it going?"])
def test_a_question_about_the_work_is_known(text):
    assert progress.asks_how_far(text)


@pytest.mark.parametrize("text", ["what are you doing with my database?", "add a progress bar", "bitince haber ver", "status badges should be green"])
def test_anything_else_goes_to_the_model(text):
    assert not progress.asks_how_far(text)


def test_who_gets_a_brainstorm():
    assert progress.is_big("build me a habit tracker app")
    assert not progress.is_big("fix the bug in main.py") and not progress.is_big("hello") and not progress.is_big("build an app " + "with every detail told " * 30)
    assert all(map(progress.free_hand, ("surprise me", "you decide"))) and not progress.free_hand("make it blue")


class Slow:
    """A model that writes for as long as the test wants."""

    def __init__(self):
        self.wrote, self.seen, self.go, self.answers = 0, [], threading.Event(), []

    def start(self, stop):
        return 1.0

    def stop(self):
        pass

    def chat(self, messages, tools, effort, stop, on_text, limit=0):
        self.seen.append([dict(m) for m in messages])
        reply, wanted = Reply(), self.answers.pop(0)
        if wanted == "slow":
            self.on_call("write_file", '{"path": "style.css", "content": "')
            while not self.go.is_set() and not stop.is_set():
                time.sleep(0.01)
            reply.calls = [{"id": "s", "name": "write_file", "arguments": '{"path": "style.css", "content": "a{}"}'}]
        elif isinstance(wanted, str):
            on_text(wanted, False)
            reply.text = wanted
        else:
            import json
            reply.calls = [{"id": "c", "name": wanted[0], "arguments": json.dumps(wanted[1])}]
        return reply


def slow_desk(tmp_path, monkeypatch, *answers):
    desk, _, _, _ = at_work(tmp_path, monkeypatch)
    desk._server = Slow()
    desk._server.answers = list(answers)
    return desk


def test_it_says_how_far_it_is_without_a_break(tmp_path, monkeypatch):
    desk = slow_desk(tmp_path, monkeypatch, ("propose_plan", {"steps": "Write the page\nMake it move"}), ("mark_done", {"step": 1}), "slow", "All done.")
    desk.start("fix the style of my page")
    assert until(lambda: desk.now.startswith("write_file"))
    desk._server.wrote = 5000
    desk.say("what are you doing?")
    said = desk.lines[-1]
    assert said[0] == "luk" and "style.css" in said[1] and "Done: Write the page" in said[1] and "Next: Make it move" in said[1] and "130 lines" in said[1]
    desk._server.go.set()
    assert until(lambda: desk.state == "waiting")
    assert len(desk._server.seen) == 4 and not any("what are you doing" in str(m) for m in desk._server.seen[-1])
    desk.finish()


@pytest.mark.parametrize("wrote, calls", [(10, 5), (9000, 5)])
def test_other_words_are_heard_and_the_work_goes_on(tmp_path, monkeypatch, wrote, calls):
    answers = ["slow", "Blue it will be.", "slow", "All done."] if wrote < 1500 else ["slow", "Blue it will be.", ("write_file", {"path": "b.css", "content": "b{}"}), "All done."]
    desk = slow_desk(tmp_path, monkeypatch, ("write_file", {"path": "a.css", "content": "a{}"}), *answers)
    desk.start("fix the style of my page")
    assert until(lambda: desk.now == "write_file style.css")
    desk._server.wrote = wrote
    desk.say("make it blue please")
    if wrote > 1500:
        assert ["info", "heard"] in desk.lines
    desk._server.go.set()
    assert until(lambda: desk.state == "waiting")
    seen = desk._server.seen
    assert len(seen) == calls and "make it blue" in str(seen[2][-1]) and "Answer it first" in str(seen[2][-1])
    assert "go on with it now" in str(seen[3][-1]) and desk.lines[-1] == ["luk", "All done."]
    assert (desk.folder / "style.css").exists()
    desk.finish()


def test_what_is_written_does_not_land_in_the_users_line(tmp_path, monkeypatch):
    desk, *_ = at_work(tmp_path, monkeypatch)
    desk._write("Hel", False)
    desk._line("you", "status")
    desk._write("lo", False)
    assert desk.lines == [["luk", "Hello"], ["you", "status"]]


def test_a_new_project_begins_with_ideas_unless_the_user_wants_a_surprise(tmp_path, monkeypatch):
    desk, _, large, _ = at_work(tmp_path, monkeypatch, "Hm.")
    desk.start("build me a nice site")
    assert until(lambda: desk.state == "waiting") and "three clearly different directions" in large.seen[0][1]["content"]
    desk.finish()
    assert until(lambda: not desk.on)
    desk, _, large, _ = at_work(tmp_path / "2", monkeypatch, ("ask_user", {"question": "Which colour?"}), "Fine.")
    desk.start("build me a site, surprise me")
    assert until(lambda: desk.state == "waiting")
    assert "leaves the choice to you" in large.seen[0][1]["content"] and "Decide yourself" in large.seen[1][-1]["content"] and "Which colour?" not in str(desk.lines)
    desk.finish()


def test_the_answer_surprise_me_ends_the_questions(tmp_path, monkeypatch):
    desk, _, large, _ = at_work(tmp_path, monkeypatch, ("ask_user", {"question": "A, B or C?", "options": "A\nB\nC"}), ("ask_user", {"question": "Which font?"}), "Fine.")
    desk.start("build me a site")
    assert until(lambda: desk.choices)
    desk.say("surprise me")
    assert until(lambda: ["luk", "Fine."] in desk.lines) and "Which font?" not in str(desk.lines)
    desk.finish()


def test_the_cache_of_the_model_fits_beside_the_other_programs():
    from app.coworker.server import PLAIN, fitted
    fast = ["-ngl", "99", "--moe-cache-fit"]
    assert fitted(fast, 6560) == [*fast, "--moe-cache-mib", "1400"] and fitted(fast, 5000) == PLAIN
    assert fitted(fast, 0) == fast and fitted(fast, 22000) == fast and fitted(PLAIN, 6560) == PLAIN


def test_lists_come_in_every_shape():
    assert progress.listed('["One", "Two"]') == progress.listed("1. One\n2. Two") == progress.listed("- One\n- Two") == ["One", "Two"]
    assert progress.listed("click Add / see Milk / press / ", slashes=True)[:2] == ["click Add", "see Milk"] and progress.listed("one / two") == ["one / two"]
    names, more = progress.short_options(["Ledger — cream paper, serif headlines and a diary that nobody expects at all", "Surprise me"])
    assert names == ["Ledger", "Surprise me"] and "cream paper" in more


def space(tmp_path):
    return Workspace(tmp_path, lambda q: True, threading.Event())


def test_an_edit_forgives_spaces_and_shows_what_is_there(tmp_path):
    w = space(tmp_path)
    (tmp_path / "a.py").write_text("def f():\n    if x:\n        return 1\n    return 2\n")
    w.edit_file("a.py", "if x:\n    return 1", "if x:\n    y = 3\n    return y")
    assert (tmp_path / "a.py").read_text() == "def f():\n    if x:\n        y = 3\n        return y\n    return 2\n"
    with pytest.raises(Refused, match="most similar passage(.|\n)*return y"):
        w.edit_file("a.py", "        return z", "        return 5")
    (tmp_path / "b.css").write_text("a{color:red}\nb{color:red}\n")
    with pytest.raises(Refused, match="2 times"):
        w.edit_file("b.css", "red", "blue")
    w.edit_file("b.css", "red", "blue", "yes")
    assert (tmp_path / "b.css").read_text() == "a{color:blue}\nb{color:blue}\n"


def test_nothing_is_handed_over_that_nobody_looked_at(tmp_path):
    w = space(tmp_path)
    w.write_file("index.html", "<button onclick='go()'>Go</button>")
    assert "have not looked" in w.unready()
    w.checked(["ReferenceError"])
    assert "Nobody has used" in w.unready()
    w.checked(["2. click Go ERROR"], tried=True)
    assert "still found this" in w.unready()
    w.checked([], tried=True)
    assert "ReferenceError" in w.unready()  # using it does not take back what looking at it found
    w.checked([])
    assert not w.unready()
    w.write_file("index.html", "<b>x</b>")
    assert w.unready()


PAGE = """<!doctype html><meta name=viewport content="width=device-width"><title>T</title><style>body{margin:0;font:16px sans-serif}.w{width:1500px}.low{color:#ccc;background:#fff}</style>
<p class=low>pale words here</p><div class=w>wide</div><input id=t placeholder="New task"><button onclick="add()">Add</button><button>Dead</button><button onclick="boom()">Broken</button>
<ul id=l></ul><script>function add(){l.innerHTML+='<li>'+t.value+'</li>'}</script>"""


@pytest.mark.skipif(not browser.edge(), reason="needs Edge")
def test_a_real_page_is_measured_and_used(tmp_path):
    w = space(tmp_path)
    (tmp_path / "i.html").write_text(PAGE)
    said = w.look_at_page("i.html")
    assert 'when these are pressed' in said and '"Dead"' in said and '"Broken" (Reference' in said and '"Add"' not in said.split('when these are pressed')[1].split('\n')[0]
    assert "too wide" in said and "hard to read" in said and len(w.pictures) == 2
    said = w.try_page("i.html", "type Milk into New task\nclick Add\nsee Milk\nclick Dead\nclick Broken\nclick Nobody")
    assert "3. see Milk: ok" in said and "4. click Dead, but nothing" in said and "boom is not defined" in said and "FAILED" in said and "3 of 6" in said
