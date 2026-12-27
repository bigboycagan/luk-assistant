"""The lesson for claps, and what plays if Spotify does not. Made-up sounds, nothing is heard."""
import types

import numpy as np

from app.audio.own_claps import OwnClaps, measure
from app.configuration.settings import Settings
from app.tools.base import ToolError
from app.tools.toolbox import Toolbox
from tests.clap_rates import OTHER, clap, heard, room, taught


def test_claps_from_the_door_count_and_keys_do_not_after_the_lesson():
    own, g = taught(), np.random.default_rng(3)
    pairs = [[(1.5, room(clap(g, 1500), g, 1.0)), (2.0, room(clap(g, 1500), g, 1.0))] for _ in range(20)]
    assert sum(heard(p, g, own) for p in pairs) >= 17
    for name, make in OTHER.items():
        assert not any(heard([(1.5, room(make(g), g, 0.3)), (2.0, room(make(g), g, 0.3))], g, own) for _ in range(12)), name


def test_guests_who_applaud_do_not_start_the_song():
    g = np.random.default_rng(4)
    for _ in range(8):
        assert not heard([(at, room(clap(g, g.uniform(900, 2600)), g, 0.5)) for at in 1.5 + np.cumsum(g.uniform(0.06, 0.3, 25))], g, None)


def test_a_muddle_teaches_nothing(tmp_path):
    g, own = np.random.default_rng(1), OwnClaps()
    own.forget()
    assert own.learn([measure(clap(g, 1500).astype(np.float32))] * 3) == 0 and not own.known


def test_the_file_plays_if_spotify_does_not_start(monkeypatch):
    def fail(*_):
        raise ToolError("Spotify is open, but the song has not started.")

    box, hushed = Toolbox(Settings(greeting_song="song.mp3", entrance_songs=[{"link": "x", "title": "Back In Black", "speak_at": 6}]), None), []
    box.media = types.SimpleNamespace(has_spotify=lambda: True, position=lambda: None, plays=lambda t: False, play_track=fail, hush_spotify=lambda: hushed.append(1))
    monkeypatch.setattr(box, "call", lambda name, args: "Playing song.")
    assert box.play_song() == "Playing song." and box.speak_at() == 0


def test_accepted_claps_keep_the_profile_tuned_without_loosening_it():
    """reinforce lets real claps refresh the picture (per room and person) but never widens what counts as a clap."""
    own, g = taught(), np.random.default_rng(7)
    count, limit = len(own._samples), own._limit
    # a sound unlike the user's claps is ignored
    import numpy as _np
    before = own._samples.copy()
    assert own.reinforce([_alien_sound()]) == 0
    assert own._limit == limit and len(own._samples) == count and _np.array_equal(own._samples, before)
    # a clap in the user's own style is taken in; the count and the limit do not change
    taken = own.reinforce([room(clap(g, 1500), g, 1.0)])
    assert taken == 1 and len(own._samples) == count and own._limit == limit


def _alien_sound():
    import numpy as _np
    return (_np.sin(2 * _np.pi * 110 * _np.arange(1600) / 16000)).astype(_np.float32)
