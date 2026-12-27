"""Names LUK does not use, and the songs that take turns."""
import types

import pytest

from app.configuration.settings import Settings
from app.memory.memory import Memory
from app.memory.respect import holy
from app.memory.store import Store
from app.tools.toolbox import Toolbox


@pytest.mark.parametrize("name", ["my god", "My God", "Allah", "A l l a h", "4llah", "Al.lah", "goood", "g-o-d"])
def test_holy_names(name):
    assert holy(name)


@pytest.mark.parametrize("name", ["Abdullah", "Godfrey", "Rabia", "Patron", "Christian", "Mr Stark", "", "sir"])
def test_ordinary_names(name):
    assert not holy(name)


def test_a_holy_name_changes_nothing(tmp_path):
    memory = Memory(Store("memory", {"name": "Deniz", "address": "boss", "items": [], "talks": []}, tmp_path), Store("unread", [], tmp_path))
    assert not memory.set_name("Deniz", "my god") and memory.address == "boss"
    assert memory.set_name("Deniz", "chief") and memory.address == "chief"


def test_the_songs_take_turns():
    songs = [{"link": f"spotify:track:{c * 22}", "title": c, "speak_at": 6 if c == "C" else 0} for c in "ABC"]
    box, played, at = Toolbox(Settings(entrance_songs=songs), None), [], [100.0]
    box._last_song.set("")
    box.media = types.SimpleNamespace(has_spotify=lambda: True, position=lambda: at[0], plays=lambda title: True, play_track=lambda link, stop, title: played.append(title) or f"Playing {title} on Spotify.")
    for _ in range(4):
        box.play_song()
    assert played == ["A", "B", "C", "A"] and box.speak_at() == 0
    at[0] = 5.0
    assert box.play_song() == "Already playing."  # clapped again just after the start


@pytest.mark.parametrize("said", ["Play some music", "Play music", "Play Spotify mix", "Play my liked songs", "Shuffle my liked songs on Spotify", "Put on some music", "Play something from Spotify", "Play a song"])
def test_music_without_a_name_is_the_liked_songs(said, monkeypatch):
    from app.tools import router

    box = Toolbox(Settings(), None)
    liked = []
    monkeypatch.setattr(box.media, "has_spotify", lambda: True)
    monkeypatch.setattr(box.media, "play_liked", lambda: liked.append(1) or "Shuffling.")
    tool, arguments = router.route(said, box)
    assert tool == "play_online"
    box.media.play_online(**arguments)
    assert liked


@pytest.mark.parametrize("said, song", [("Play my song", "my song"), ("Play Music by Madonna", None), ("Play Back in Black", None), ("Play Something Just Like This", None)])
def test_named_music_is_not(said, song, monkeypatch):
    from app.tools import router
    from app.tools.media import unnamed

    box = Toolbox(Settings(), None)
    monkeypatch.setattr(box.media, "has_spotify", lambda: True)
    tool, arguments = router.route(said, box)
    assert (tool, arguments) == ("play_music", {"path": "my song"}) if song else not unnamed(arguments["song"])
