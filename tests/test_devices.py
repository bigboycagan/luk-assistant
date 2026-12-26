"""A sound device that comes or goes. LUK must not open the microphone again without a reason."""
import types

from app.assistant.service import Service


def service(monkeypatch, now, **state):
    from app.audio import devices

    monkeypatch.setattr(devices, "connected", lambda: now)
    repaired = []
    fake = types.SimpleNamespace(_connected=("a",), mic_problem="", mic=types.SimpleNamespace(lost=False), _repair=repaired.append)
    for name, value in state.items():
        setattr(fake, name, value)
    return fake, repaired


def test_a_message_without_a_new_device_changes_nothing(monkeypatch):
    fake, repaired = service(monkeypatch, ("a",))
    Service._compare(fake)
    assert not repaired


def test_a_new_device_is_taken_once(monkeypatch):
    fake, repaired = service(monkeypatch, ("a", "headset"))
    Service._compare(fake)
    Service._compare(fake)
    assert repaired == [True]


def test_a_microphone_that_failed_is_tried_again(monkeypatch):
    fake, repaired = service(monkeypatch, ("a",), mic_problem="I can't find a working microphone.")
    Service._compare(fake)
    assert repaired == [True]
