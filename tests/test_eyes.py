"""The live picture and the ready list of controls, without a real screen."""
import time

import numpy as np
import pytest

from app.tools import eyes as module
from app.tools.eyes import HIGH, WIDE, Eyes, differ


class FakeReader:
    def __init__(self):
        self.reads = 0

    def controls(self, handle):
        self.reads += 1
        return [("OK", "button", 5, 5, False)]


@pytest.fixture
def scene(monkeypatch):
    """A window whose picture the test can change."""
    state = {"picture": np.zeros((HIGH, WIDE), np.int16), "handle": 7}
    monkeypatch.setattr(module, "small_picture", lambda handle: state["picture"].copy())
    eyes, reader = Eyes(lambda: state["handle"]), FakeReader()
    eyes._until = time.monotonic() + 60
    return state, eyes, reader


def look(eyes, reader, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        eyes._look(reader)
        time.sleep(0.02)


def test_a_blinking_cursor_is_no_change():
    one = np.zeros((HIGH, WIDE), np.int16)
    other = one.copy()
    other[10:20, 10:12] = 200
    assert not differ(one, other)
    other[10:40, 10:40] = 200
    assert differ(one, other) and differ(None, one)


def test_controls_are_read_once_when_the_picture_stands_still(scene):
    state, eyes, reader = scene
    look(eyes, reader, 0.4)
    assert reader.reads == 1 and eyes.controls(7) == [("OK", "button", 5, 5, False)]
    state["picture"][:50] = 200
    eyes._look(reader)
    assert eyes.controls(7) is None  # the old list no longer counts
    look(eyes, reader, 0.4)
    assert reader.reads == 2 and eyes.controls(7)
    assert eyes.controls(8) is None  # another window


def test_an_old_list_is_not_used(scene):
    state, eyes, reader = scene
    look(eyes, reader, 0.4)
    eyes.rest()
    assert eyes.controls(7) is None


def test_settle_waits_for_the_change_and_then_for_calm(scene, monkeypatch):
    state, eyes, reader = scene
    monkeypatch.setattr(module, "Reader", lambda: reader)
    eyes.watch(10)
    time.sleep(0.4)
    begun = time.monotonic()
    assert not eyes.settle(begun)  # nothing happens
    assert 0.3 < time.monotonic() - begun < 0.8
    begun = time.monotonic()
    state["picture"][:50] = 200
    assert eyes.settle(begun)
    assert time.monotonic() - begun < 1.0
    assert eyes.rate > 5
