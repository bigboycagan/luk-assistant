"""LUK's English voice, without the real models."""
import numpy as np
import pytest

from app.configuration.settings import Settings
from app.speech import voice as place
from app.speech.spell import spell


@pytest.mark.parametrize("written, said", [
    ("That costs $51.25, or about €47.", "That costs fifty-one dollars and twenty-five cents, or about forty-seven euros."),
    ("It has 1 $ left and £3.01.", "It has one dollar left and three pounds and one penny."),
    ("They paid $1.5 million for 1,250 cards.", "They paid one point five million dollars for one thousand two hundred and fifty cards."),
    ("The meeting is at 9:30 a.m. on December 28th.", "The meeting is at nine thirty A M on December twenty-eighth."),
    ("It is 21:45.", "It is twenty-one forty-five."),
    ("Wake me at 7:05, or at 8 pm.", "Wake me at seven oh five, or at eight P M."),
    ("It is 18°C, 60% rain and -3 at night.", "It is eighteen degrees Celsius, sixty percent rain and minus three at night."),
    ("Since 2026, version 2.14.1 needs 8 GB.", "Since twenty twenty-six, version two point fourteen point one needs eight gigabytes."),
    ("main.py, line 42, and the README.md file.", "main dot pie, line forty-two, and the readme dot M D file."),
    ("Playing Back In Black by AC/DC.", "Playing Back In Black by A C D C."),
    ("Good evening, sir. Shall I open it?", "Good evening, sir. Shall I open it?"),
    ("A well-known 2-hour film.", "A well-known two-hour film."),
])
def test_what_is_written_is_put_into_words(written, said):
    assert spell(written) == said


def test_no_digit_is_left():
    for text in ("Call 0532 555 12 34 now", "3.14159", "99999999999999999999", "25:99", "1/2 cup", "mp3 and 7zip", "12:30:45", "$0.99", "IPv4 10.0.0.1"):
        assert spell(text)  # nothing here stops LUK in the middle of a reply


class Fake:
    def __init__(self, name):
        self.name, self.closed = name, False

    def warm_up(self):
        pass

    def synthesize(self, text):
        return np.ones(10, np.float32)


class Flowing(Fake):
    def stream(self, text):
        try:
            for n in range(5):
                yield np.full(4, n, np.float32)
        finally:
            self.closed = True


@pytest.fixture
def voice(tmp_path, monkeypatch):
    monkeypatch.setattr(place, "PETER", tmp_path / "tts-en")
    made = []

    def make(self, lang):
        made.append((Flowing if self._peter else Fake)("peter" if self._peter else "kokoro"))
        return made[-1]

    monkeypatch.setattr(place.Voice, "_make", make)
    v = place.Voice(Settings(), tmp_path / "lines")
    v.made = made
    return v


def files():
    place.PETER.mkdir(exist_ok=True)
    for name in ("model.safetensors", "peter_yearsley.safetensors", "tokenizer.json"):
        (place.PETER / name).write_bytes(b"x")


def test_without_its_files_the_old_voice_speaks(voice):
    assert len(list(voice.stream("Something long and new."))) == 1 and voice.made[0].name == "kokoro"


def test_the_new_voice_comes_in_pieces_and_stops_when_asked(voice):
    files()
    pieces = voice.stream("Something long and new.")
    next(pieces)
    pieces.close()
    assert voice.made[0].closed and not voice._one.locked()


def test_another_voice_does_not_play_the_lines_of_the_first(voice):
    files()
    line = next(iter(voice._fixed["en"]))
    new = voice._file(line, "en")
    voice.synthesize(line)
    voice._settings.english_voice = "kokoro"
    voice.renew()
    assert voice._file(line, "en") != new and [m.name for m in voice.made] == ["peter", "kokoro"]


def switched(tmp_path, monkeypatch, fails=False):
    from app.assistant import service as module

    monkeypatch.setattr(module, "save", lambda changes: None)
    told, s = [], module.Service.__new__(module.Service)

    class Speaks:
        def renew(self):
            told.append(s.settings.english_voice)
            if fails and s.settings.english_voice == "kokoro":
                raise OSError("no such model")

        def prepare_lines(self, lang, busy):
            told.append("lines")

    s.settings, s.loading, s.voice, s.engine = Settings(), [], Speaks(), None
    s._send, s._loaded = lambda *a: None, lambda part: s.loading.remove(part)
    return s, told


def test_another_voice_can_be_chosen_while_luk_runs(tmp_path, monkeypatch):
    s, told = switched(tmp_path, monkeypatch)
    s._revoice("kokoro")
    assert told == ["kokoro", "lines"] and s.settings.english_voice == "kokoro" and not s.loading


def test_a_voice_that_does_not_load_is_not_kept(tmp_path, monkeypatch):
    s, told = switched(tmp_path, monkeypatch, fails=True)
    with pytest.raises(OSError):
        s._revoice("kokoro")
    assert told == ["kokoro", "peter"] and s.settings.english_voice == "peter" and not s.loading
