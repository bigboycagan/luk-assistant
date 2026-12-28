"""The coworker's hands and the hand-over between the two models, with stand-ins for both models."""
import json
import threading
import time

import pytest

from app.configuration.settings import Settings
from app.coworker import desk as desks, runs, workspace as spaces
from app.coworker.desk import Desk, shorten, size
from app.coworker.server import Reply, ServerError
from app.coworker.workspace import Refused, Workspace
from app.memory.store import Store


def space(tmp_path, yes=True):
    asked = []
    return Workspace(tmp_path, lambda q: asked.append(q) or yes, threading.Event()), asked


def test_nothing_outside_the_project(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    (tmp_path / "other.txt").write_text("x")
    (root / ".env").write_text("KEY=1")
    work, _ = space(root)
    for bad in ("../other.txt", str(tmp_path / "other.txt"), ".env", ".luk/job.json", "C:/Windows/win.ini"):
        with pytest.raises(Refused):
            work.read_file(bad)
        with pytest.raises(Refused):
            work.write_file(bad, "y")
    assert (tmp_path / "other.txt").read_text() == "x" and "KEY" not in work.search("KEY")


def test_changes_keep_a_copy(tmp_path):
    work, _ = space(tmp_path)
    work.write_file("a.py", "x = 1\n")
    (tmp_path / "b.py").write_text("y = 1\ny = 2\n")
    assert "Changed" in work.edit_file("b.py", "y = 1", "y = 5")
    assert (tmp_path / "b.py").read_text() == "y = 5\ny = 2\n"
    assert next((tmp_path / ".luk" / "before").glob("*/b.py")).read_text() == "y = 1\ny = 2\n"
    with pytest.raises(Refused):
        work.edit_file("b.py", "y = ", "z")
    assert "Warning" in work.write_file("c.py", "def (")


def test_deleting_and_running_need_a_yes(tmp_path):
    work, asked = space(tmp_path, yes=False)
    work.write_file("a.py", "print(1)")
    for act in (lambda: work.delete_file("a.py"), lambda: work.run_python("a.py"), lambda: work.install_package("pygame")):
        with pytest.raises(Refused):
            act()
    assert len(asked) == 3 and (tmp_path / "a.py").exists()


def test_programs_run_and_end(tmp_path):
    work, asked = space(tmp_path)
    work.write_file("a.py", "print(input() * 2)")
    assert "Exit code 0" in (said := work.run_python("a.py", typed_input="ha")) and "haha" in said
    work.write_file("b.py", "while True: pass")
    assert "still running" in work.run_python("b.py", seconds=3)
    assert len(asked) == 1
    work.write_file("test_a.py", "def test_one():\n    assert 1 == 2\n")
    assert "Exit code 1" in work.run_tests()


def test_old_results_make_room():
    messages = [{"role": "system", "content": "r"}, {"role": "user", "content": "job"}]
    for n in range(30):
        messages += [{"role": "assistant", "content": "", "tool_calls": [{"id": str(n), "type": "function", "function": {"name": "write_file", "arguments": json.dumps({"path": "a", "content": "z" * 3000})}}]},
                     {"role": "tool", "tool_call_id": str(n), "content": "w" * 3000}]
    short = shorten(messages, 20000)
    assert size(short) < 20000 and short[:2] == messages[:2] and short[-6:] == messages[-6:] and short[2]["role"] == "assistant"
    for one, two in zip(short, short[1:]):
        json.loads(one["tool_calls"][0]["function"]["arguments"]) if one.get("tool_calls") else None
        assert two["role"] != "tool" or one.get("tool_calls")


class Small:
    def __init__(self):
        self.log = []

    def write(self, rules, request, limit=0):
        self.log.append("write")
        return '{"steps": ["Write it", "Test it"]}' if "JSON" in rules else 'FILE: main.py\n```python\nprint("hi")\n```'

    away = False

    def step_aside(self):
        self.away = True
        self.log.append("aside")

    def come_back(self):
        self.away = False
        self.log.append("back")


class Large:
    def __init__(self, *replies, broken=None):
        self.replies, self.broken, self.seen, self.log = list(replies), broken, [], []

    def start(self, stop):
        self.log.append("start")
        if self.broken:
            raise ServerError(self.broken)
        return 1.0

    def stop(self):
        self.log.append("stop")

    def chat(self, messages, tools, effort, stop, on_text, limit=0):
        self.seen.append([dict(m) for m in messages])
        reply, wanted = Reply(), self.replies.pop(0)
        if isinstance(wanted, str):
            reply.text = wanted
            on_text(wanted, False)
        else:
            reply.calls = [{"id": "c1", "name": wanted[0], "arguments": json.dumps(wanted[1])}]
        return reply


def until(what, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.01)
    return False


def at_work(tmp_path, monkeypatch, *replies, broken=None):
    monkeypatch.setattr(desks, "installed", lambda s: True)
    monkeypatch.setattr(Desk, "_read_ahead", lambda self, enough: None)
    small, large, said = Small(), Large(*replies, broken=broken), []
    desk = Desk(Settings(projects_folder=str(tmp_path)), small, lambda: None, said.append, large, Store("coworker", {}, tmp_path))
    return desk, small, large, said


def test_the_small_model_begins_and_the_large_one_goes_on(tmp_path, monkeypatch):
    desk, small, large, said = at_work(tmp_path, monkeypatch, ("write_file", {"path": "b.py", "content": "x = 1"}), "All done.", "Blue it is.")
    desk.start("write a small greeting program")
    assert until(lambda: desk.state == "waiting")
    assert small.log == ["aside"]  # the request goes straight to Mark; the 9B only steps aside
    assert (desk.folder / "b.py").read_text() == "x = 1"
    assert "greeting program" in large.seen[0][1]["content"] and "plan it yourself" in large.seen[0][1]["content"]
    assert "finished" in said[-1]
    desk.say("make it blue")
    assert until(lambda: ["luk", "Blue it is."] in desk.lines and desk.state == "waiting")
    desk.finish()
    assert until(lambda: not desk.on)
    assert small.log[-1] == "back" and large.log[-1] == "stop" and not desk.unfinished


def test_if_it_does_not_load_the_small_one_returns_and_the_work_is_kept(tmp_path, monkeypatch):
    desk, small, large, said = at_work(tmp_path, monkeypatch, broken="There was not enough memory for the large model.")
    desk.start("write a small greeting program")
    assert until(lambda: not desk.on)
    assert small.log[-1] == "back" and "not enough memory" in said[-1] and desk.unfinished
    large.broken, large.replies = None, ["Going on."]
    desk.resume()
    assert until(lambda: desk.state == "waiting")
    assert "after a break" in large.seen[0][-1]["content"]
    desk.close()


def test_permission_comes_from_the_user_alone(tmp_path, monkeypatch):
    desk, small, large, said = at_work(tmp_path, monkeypatch, ("write_file", {"path": "main.py", "content": "print(1)"}), ("delete_file", {"path": "main.py"}), ("delete_file", {"path": "./main.py"}), "Done.")
    desk.start("write a small greeting program")
    assert until(lambda: desk.question)
    desk.say("no")
    assert until(lambda: "refused" in [t for _, t in desk.lines]) and until(lambda: desk.question)
    assert (desk.folder / "main.py").exists()
    desk.say("yes")
    assert until(lambda: desk.state == "waiting") and not (desk.folder / "main.py").exists()
    desk.finish()
    assert until(lambda: not desk.on)


@pytest.mark.parametrize("said, tool", [
    ("Have the coworker build a chess game", "coworker"), ("Build a chess game with the large model", "coworker"), ("Ask your coworker to fix the login page in my shop project", "coworker"),
    ("Send the coworker away", "coworker_end"), ("Bring back the large model", "coworker_resume"), ("Write a snake game", "write_program"),
])
def test_words_for_the_coworker(said, tool):
    from app.tools import router
    from app.tools.toolbox import Toolbox

    found = router.route(said, Toolbox(Settings(), None))
    assert found and found[0] == tool, found


def test_the_result_is_handed_over_and_opens(tmp_path, monkeypatch):
    page = {"path": "site/index.html", "content": "<!doctype html><title>Bakery</title><h1>Bread</h1>"}
    monkeypatch.setattr(desks.Workspace, "unready", lambda self: "")  # that it has to be looked at first is tested in test_mark_awake.py
    desk, small, large, said = at_work(tmp_path, monkeypatch, ("write_file", page), ("hand_over", {"summary": "A page for a bakery.", "start": "Press Open.", "untested": "None", "open": "../x.html"}),
                                       ("hand_over", {"summary": "A page for a bakery.", "start": "Press Open.", "untested": "The contact form.", "open": "site/index.html"}))
    desk.start("write a website for a bakery")
    assert until(lambda: desk.state == "waiting")
    told = [line for line in desk.lines if line[0] in ("made", "use", "untested")]
    assert told == [["made", "A page for a bakery."], ["use", "Press Open."], ["untested", "The contact form."]]
    assert desk.result.name == "index.html" and any("finished" in line for line in said)
    opened = []
    monkeypatch.setattr(desks.os, "startfile", lambda file, cwd="": opened.append((file, cwd)))
    assert "index.html" in desk.open_result() and opened[0][0] == desk.folder / "site" / "index.html"
    desk.finish()
    assert until(lambda: not desk.on) and desk.result.name == "index.html"  # the button stays afterwards
    later = Desk(desk._settings, None, lambda: None, lambda line: None, server=large, store=desk._last)
    assert later.result.name == "index.html"  # and after a restart


def test_an_exe_needs_a_yes_for_the_download(tmp_path, monkeypatch):
    work, asked = space(tmp_path, yes=False)
    work._may_run = True
    monkeypatch.setattr("app.coworker.workspace.FOLDER", tmp_path / "data")
    work.write_file("main.py", "print(1)")
    with pytest.raises(Refused):
        work.build_exe("main.py")
    assert "PyInstaller" in asked[0]


def test_another_project_begins_without_loading_again(tmp_path, monkeypatch):
    desk, small, large, said = at_work(tmp_path, monkeypatch, "First done.", "Second done.")
    desk.start("write a small greeting program")
    assert until(lambda: desk.state == "waiting")
    first = desk.folder
    desk.switch("make a page about bread")
    assert until(lambda: len(large.seen) == 2 and desk.state == "waiting")
    assert desk.folder != first and large.log == ["start"] and small.log == ["aside"]
    assert "bread" in str(large.seen[1]) and "small greeting program" not in str(large.seen[1])  # nothing of the other project comes along
    desk.finish()
    assert until(lambda: not desk.on) and large.log == ["start", "stop"]


def test_a_word_to_luk_brings_the_small_model_back(tmp_path, monkeypatch):
    desk, small, large, said = at_work(tmp_path, monkeypatch, "Done.")
    assert small.called() is False  # nothing to give back
    desk.start("write a small greeting program")
    assert until(lambda: desk.state == "waiting")
    assert small.called() is True and small.log == ["aside", "back"]
    assert until(lambda: not desk.on)


def test_mark_rests_when_memory_is_short(tmp_path, monkeypatch):
    desk, small, large, said = at_work(tmp_path, monkeypatch, "Done.")
    monkeypatch.setattr(desks, "SCARCE", 1 << 60)
    desk.start("write a small greeting program")
    assert until(lambda: desk.state == "waiting")
    assert until(lambda: not desk.on, 15)


def test_a_long_program_goes_on_in_the_background(tmp_path, monkeypatch):
    monkeypatch.setattr(spaces, "SECONDS", 2)
    work, _ = space(tmp_path)
    work.write_file("film.py", "import time\nfor i in range(1, 11):\n    print(f'{i}/10')\n    time.sleep(0.5)\nopen('film.txt', 'w').write('ready')")
    said = work.run_python("film.py", seconds=60)
    assert said.startswith("Run 1.") and "goes on" in said and "/10, about" in said and not (tmp_path / "film.txt").exists()
    assert work.runs.busy
    said = work.wait_for_run(seconds=30)
    assert said.startswith("Exit code 0.") and "10/10" in said and (tmp_path / "film.txt").read_text() == "ready"
    assert not work.runs.live


def test_what_a_command_starts_is_not_killed_with_it(tmp_path):
    work, _ = space(tmp_path)
    work.write_file("film.py", "import time\ntime.sleep(4)\nopen('film.txt', 'w').write('ready')")
    said = work.run_command('Start-Process python -ArgumentList "film.py" -NoNewWindow')
    assert "the program it started goes on" in said, said
    assert "is over" in work.wait_for_run(seconds=30) and (tmp_path / "film.txt").exists()


def test_long_runs_end_by_stop_by_the_clock_and_with_the_job(tmp_path, monkeypatch):
    monkeypatch.setattr(spaces, "SECONDS", 1)
    work, _ = space(tmp_path)
    work.write_file("loop.py", "while True: pass")
    work.run_python("loop.py", seconds=91)
    process = work.runs.all[1].process
    assert "ended" in work.stop_run() and process.poll() is not None
    work.run_python("loop.py", seconds=91)
    work._stop.set()
    assert until(lambda: not work.runs.live)
    work._stop.clear()
    work.run_python("loop.py", seconds=91)
    work.runs.end()
    assert work.runs.all[3].process.poll() is not None
    monkeypatch.setattr(runs, "MOST_OUTPUT", 1000)
    monkeypatch.setattr(runs, "LOOK", 0.2)
    work.write_file("talk.py", "while True: print('x' * 100)")
    work.run_python("talk.py", seconds=91)
    assert "too much output" in work.wait_for_run(seconds=20)


def test_mark_says_when_it_is_stuck_and_then_stops(tmp_path, monkeypatch):
    fail = lambda n: ("run_tests", {"n": n})  # noqa: E731   a wrong argument is a failed run too
    desk, small, large, said = at_work(tmp_path, monkeypatch, *(fail(n) for n in range(5)), "The tests cannot start.", *(fail(n) for n in range(5, 10)), fail(11), "It does not work. Shall I make a simpler one?")
    desk.start("write a small greeting program")
    assert until(lambda: desk.state == "waiting", 20)
    assert "Most of your last runs failed" in str(large.seen[5][-1]) and "stuck a second time" in str(large.seen[11][-1])
    assert sum("stuck" in line for line in said) == 2 and "finished" not in " ".join(said) and not large.replies
    desk.finish()
    assert until(lambda: not desk.on)


def test_mark_says_how_far_it_is_when_it_takes_long(tmp_path, monkeypatch):
    monkeypatch.setattr(desks, "REPORT", -1)
    desk, small, large, said = at_work(tmp_path, monkeypatch, "Half of it is ready, ten minutes more.")
    large.replies.append("x")
    monkeypatch.setattr(desks.Desk, "_announce", None, raising=False)
    desk._announce = lambda line: (said.append(line), monkeypatch.setattr(desks, "REPORT", 9999))
    desk.start("write a small greeting program")
    assert until(lambda: desk.state == "waiting")
    assert "needs longer" in said[0] and "Go on with the work" in str(large.seen[1][-1]) and "finished" in said[-1]
    desk.finish()
    assert until(lambda: not desk.on)


def test_no_hand_over_while_its_program_still_works(tmp_path, monkeypatch):
    monkeypatch.setattr(spaces, "SECONDS", 1)
    film = {"path": "film.py", "content": "import time\nfor i in range(1, 9):\n    print(f'{i}/8 of 80', flush=True)\n    time.sleep(0.5)\nopen('film.txt', 'w').write('ready')"}
    desk, small, large, said = at_work(tmp_path, monkeypatch, ("write_file", film), ("run_python", {"path": "film.py", "seconds": 100}), ("hand_over", {"summary": "A film."}), "It is being made.", "It is ready.")
    desk.full_access = True
    desk.start("make a film")
    assert until(lambda: desk.state == "waiting", 20)
    assert "not over yet" in str(large.seen[3][-1]) and "Exit code 0" in str(large.seen[4][-1]) and (desk.folder / "film.txt").exists()
    assert any(who == "note" and text.startswith("ran ") for who, text in desk.lines)
    desk.finish()
    assert until(lambda: not desk.on)


@pytest.mark.parametrize("command, verdict", [
    ("Get-Process python,ffmpeg -ErrorAction SilentlyContinue | Select Id,ProcessName,CPU", "safe"), ("Start-Sleep 85; Get-Content log.txt -Tail 2", "safe"),
    ("cd film; python build.py", "ask"), ("python build.py 1080", "ask"), ("python -c \"print(1)\"", "ask"), ("python ../x.py", "ask"), ("python C:/x.py", "ask"),
    ("python -m http.server", "ask"), ("Get-Process | Select-Object @{n='a';e={calc}}", "ask"), ("Get-Process python | Stop-Process", "ask"), ("python a.py; calc", "ask"), ("python a.py > x.txt", "ask")])
def test_waiting_and_looking_need_no_question(command, verdict):
    from app.coworker.safeguard import classify
    assert classify(command)[0] == verdict


def test_a_script_is_sent_to_run_python_first(tmp_path):
    work, asked = space(tmp_path)
    work.write_file("a.py", "print(1)")
    with pytest.raises(Refused, match="run_python"):
        work.run_command("python a.py")
    assert not asked and "Exit code 0" in work.run_command("python a.py") and len(asked) == 1


def test_mark_sees_the_pictures_it_makes(tmp_path):
    from PySide6.QtGui import QColor, QImage
    work, _ = space(tmp_path)
    picture = QImage(1920, 1080, QImage.Format.Format_RGB32)
    picture.fill(QColor("white"))
    picture.save(str(tmp_path / "white.png"))
    for x in range(900):
        for y in range(300):
            picture.setPixelColor(x, y, QColor("black"))
    picture.save(str(tmp_path / "good.png"))
    assert "plain white" in work.look_at_picture("white.png") and "plain" not in work.look_at_picture("good.png") and len(work.pictures) == 2
    (tmp_path / "bad.png").write_text("no")
    for bad in ("bad.png", "film.mp4", "../x.png"):
        with pytest.raises(Refused):
            work.look_at_picture(bad)
