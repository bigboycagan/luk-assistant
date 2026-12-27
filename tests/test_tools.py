"""Routing, matching and permissions, against this computer's real app list. Nothing is opened."""
import types

import pytest

from app.configuration.settings import Settings
from app.security.permissions import PermissionGate
from app.tools import router, system
from app.tools.router import beyond_reach, claims_action, looks_like_action, route
from app.tools.toolbox import Toolbox
from app.wakeword.phrases import after_wake_word


@pytest.fixture(scope="module")
def box():
    return Toolbox(Settings(), types.SimpleNamespace(stop_music=lambda: None, music_ahead=0))


@pytest.mark.parametrize("said,tool,value", [
    ("Check this out.", "check_this", None), ("Can you check this out?", "check_this", None), ("What's wrong with my code?", "check_this", None),
    ("Take a look at this error.", "check_this", None), ("Why is it not working?", "check_this", None),
    ("Shut down.", "go_offline", None), ("Go offline.", "go_offline", None), ("Shut down the computer.", "run_approved_command", "shut down"),
    ("What did we talk about yesterday?", "recall_talks", "yesterday"),
    ("Open YouTube.", "open_website", "youtube"),
    ("Open Steam.", "open_app", "Steam"),
    ("Open CMD.", "open_app", "CMD"),
    ("Could you please open Visual Studio Code?", "open_app", "Visual Studio Code"),
    ("Open my downloads folder.", "open_file", "downloads folder"),
    ("Open that folder.", "open_file", "it"),
    ("Open it.", "open_file", "it"),
    ("Find my holiday photos.", "find_file", "my holiday photos"),
    ("Search for Linux gaming in Chrome.", "search_in_browser", "Linux gaming"),
    ("Search for cats and dogs", "search_web", "cats and dogs"),
    ("Search for cats on YouTube", "search_in_browser", "cats"),
    ("Search for the best keyboard in the world.", "search_web", "the best keyboard in the world"),
    ("Tell me my GPU temperature.", "get_gpu_stats", None),
    ("Set the volume to 30%.", "change_volume", "30"),
    ("Set the volume to 30 percent.", "change_volume", "30"),
    ("Mute.", "change_volume", "mute"),
    ("What time is it?", "get_time", None),
    ("How much RAM am I using?", "get_system_stats", None),
    ("Play Elden Ring.", "open_app", "Elden Ring"),
    ("Play some music.", "play_online", "liked songs"),
    ("Play Get Lucky by Daft Punk.", "play_online", "Get Lucky by Daft Punk"),
    ("Play Back in Black on Spotify.", "play_online", "Back in Black"),
    ("Pause the video.", "control_media", "pause"),
    ("Next song.", "control_media", "next"),
    ("I want to make a wooden table.", "research_topic", "make a wooden table"),
    ("I'd like to build a snake game in Unity.", "research_topic", "build a snake game in Unity"),
    ("Help me learn Blender.", "research_topic", "learn Blender"),
    ("Write me a snake game.", "write_program", "a snake game"),
    ("Can you write a Python script that renames photos?", "write_program", "a Python script that renames photos"),
    ("Run it.", "run_program", None),
    ("Fix it.", "fix_program", None),
    ("Click on Subscribe.", "click", "Subscribe"),
    ("Press enter.", "press_key", "enter"),
    ("Type hello world.", "type_text", "hello world"),
    ("Scroll down.", "scroll", "down"),
    ("What's on my screen?", "look_at_screen", None),
    ("Close Chrome.", "close_window", "Chrome"),
    ("Close this tab.", "press_key", "close tab"),
    ("Stop the music.", "stop_music", None),
    ("Restart the computer.", "run_approved_command", "restart"),
    ("Open the calculator.", "open_app", "calculator"),
    ("Open github.com", "open_website", "github.com"),
])
def test_routes(box, said, tool, value):
    name, arguments = route(said, box)
    assert name == tool
    if value:
        assert value in arguments.values()


@pytest.mark.parametrize("said", [
    "How are you?", "Why is Linux gaming different from Windows?", "What is the capital of France?",
    "Open Steam and then play some music.", "Delete my homework folder.", "Tell me about time travel.",
    "What is the difference between RAM and storage?", "How much RAM do I need for games?"])
def test_leaves_the_rest_to_the_model(box, said):
    assert route(said, box) is None


def test_apps(box):
    assert box.apps.find("cmd")[1].endswith("cmd.exe")
    assert box.apps.find("banana split") is None


def test_find_then_open_that_folder(tmp_path):
    (tmp_path / "Holiday Photos").mkdir()
    box = Toolbox(Settings(search_folders=[str(tmp_path)]), types.SimpleNamespace(stop_music=lambda: None, music_ahead=0))
    box.files._ready.wait(20)
    said = box.files.find_file("my holiday photos")
    assert "Holiday Photos" in said, said
    assert box.files.resolve("it").endswith("Holiday Photos")


def test_risky_actions_only_ask(box, monkeypatch):
    ran = []
    monkeypatch.setattr(system.subprocess, "run", lambda *a, **k: ran.append(a) or types.SimpleNamespace(returncode=0))
    for command in ("restart", "shut down", "flush dns"):
        assert "?" in box.call("run_approved_command", {"command": command})
    assert "?" in box.call("open_app", {"application_name": "uninstall node.js"})
    assert "approved list" in box.call("run_approved_command", {"command": "del /s /q C:\\"})
    assert not ran
    box.call("run_approved_command", {"command": "restart"})
    assert box.gate.take().action().startswith("Restarting")
    assert len(ran) == 1 and box.gate.pending is None


def test_programs_need_a_yes(box, tmp_path):
    script = tmp_path / "x.bat"
    script.write_text("echo hi")
    assert "Shall I run it?" in box.call("open_file", {"path": str(script)})


def test_no_tool_can_delete(box):
    assert not [n for n in box.tools if "delete" in n or "remove" in n]


@pytest.mark.parametrize("text,answer", [
    ("Yes.", True), ("Yes, please.", True), ("Go ahead.", True), ("Yes, sir.", True), ("No.", False), ("Yes, no, wait.", False),
    ("Don't do it.", False), ("What is that?", None), ("Yesterday was nice.", None), ("Yes and also tell me a story", None)])
def test_reading_a_yes(text, answer):
    assert PermissionGate.read(text) is answer


def test_a_question_lapses():
    gate = PermissionGate(seconds=-1)
    gate.ask("Sure?", lambda: "ran")
    assert gate.take() is None


@pytest.mark.parametrize("text,rest", [
    ("Hey Luke, open YouTube.", "open YouTube."), ("Hey Luke.", ""), ("Luke, what time is it?", "what time is it?"), ("Hey, look.", ""),
    ("Bye then. Hey Luke, open Steam.", "open Steam."), ("Hey, look at this new game.", None), ("Hey Lucas, how are you?", None),
    ("Good luck with your exam.", None), ("Look at that.", None), ("I saw Luke yesterday.", None)])
def test_wake_phrase(text, rest):
    assert after_wake_word(text) == rest


def test_action_words():
    assert looks_like_action("Could you get some music going?") and not looks_like_action("Why is the sky blue?")


def test_the_model_cannot_pretend():
    for claim in ("Starting Discord for you.", "Deleting your homework folder.", "Certainly, sir. I'm opening Steam.", "I have deleted it."):
        assert claims_action(claim), claim
    for fine in ("Steam is a game store.", "I can't do that.", "Playful cats like boxes.", "Setups vary."):
        assert not claims_action(fine), fine
    assert "no way to delete" in beyond_reach("Please delete my homework folder.")
    assert beyond_reach("Open Steam.") is None


def test_graphics_card_reading():
    assert "degrees" in system.get_gpu_stats()


def test_programs_are_checked_before_they_are_kept(tmp_path):
    from app.tools.coder import Coder, problem, slug, worries

    replies = ["```python\nprint('hi'\n```", "```python\nprint('hi')\n```"]
    coder = Coder(lambda rules, request: replies.pop(0), str(tmp_path))
    coder._show = lambda start: start
    coder.write_program("a script that greets me")
    assert coder.last.read_text(encoding="utf-8") == "print('hi')\n" and not replies
    assert coder.run_question() == "Shall I run it?"
    assert worries("import shutil; shutil.rmtree('x')") == ["changes or deletes files"]
    assert problem("<html><script>", "html")
    assert slug("Write me a simple snake game") == "snake-game"


def test_screen_matching_and_sensitive_names():
    from app.tools.screen import _SENSITIVE, Spot, best

    spots = [Spot("Save As", "button", 1, 1), Spot("Save", "button", 2, 2), Spot("Settings and more", "button", 3, 3), Spot("Subscribe", "text", 4, 4)]
    assert best("the save button", spots).x == 2
    assert best("settings", spots).x == 3
    assert best("subscribe", spots).x == 4
    assert best("banana", spots) is None
    for risky in ("Delete file", "Buy now", "Gönder", "Hesabı sil", "Satın al", "Sign in", "Install"):
        assert _SENSITIVE.search(risky), risky
    for safe in ("Home", "Search", "Videos", "Silver theme", "Ayarlar", "Next"):
        assert not _SENSITIVE.search(safe), safe


@pytest.mark.parametrize("said,tools", [
    ("Launch Steam and then open the calculator.", ["open_app", "open_app"]), ("Open Steam and Discord", ["open_app", "open_app"]),
    ("Open Chrome, then mute.", ["open_app", "change_volume"]), 
    ("Open YouTube and click on the first video", None), ("Tell me about salt and pepper", None), ("Open Chrome and write a poem", None)])
def test_several_plain_commands_at_once(box, said, tools):
    from app.assistant.engine import Engine

    engine = types.SimpleNamespace(_words=router, tools=box)
    found = Engine._several(engine, said)
    assert (found and [name for name, _ in found]) == tools
