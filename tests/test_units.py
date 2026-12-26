import numpy as np

from app.speech.sentences import SentenceSplitter


def pieces(text, size=3):
    splitter, out = SentenceSplitter(), []
    for i in range(0, len(text), size):
        out += splitter.feed(text[i : i + size])
    return out + splitter.flush()


def test_splits_sentences():
    assert pieces("Hello, sir. How are you? Fine!") == ["Hello, sir.", "How are you?", "Fine!"]


def test_keeps_abbreviations_numbers_and_ordinals():
    assert pieces("Dr. Watson waits. It costs 3.5 pounds.") == ["Dr. Watson waits.", "It costs 3.5 pounds."]
    assert pieces("It is the 3. floor. Fine.") == ["It is the 3. floor.", "Fine."]


def test_long_opening_sentence_starts_at_a_comma():
    text = "Linux handles Windows games through a compatibility layer called Proton, which translates calls."
    assert pieces(text)[0].endswith("Proton,")


def test_cleaning_and_long_text():
    from app.speech.text import clean_for_speech, split_long

    assert clean_for_speech("**Hi** [there](http://x.y) 😀") == "Hi there"
    parts = split_long("word, " * 200)
    assert all(len(p) <= 280 for p in parts) and "".join(parts).count("word") == 200


def test_speaker_buffer_plays_in_order_and_stops():
    import threading

    from app.audio.devices import Speaker

    speaker = Speaker.__new__(Speaker)  # the buffer logic alone, without opening a device
    speaker._ready = lambda: None
    speaker._lock, speaker._pending, speaker._offset = threading.Lock(), [], 0
    speaker.queued = speaker.played = 0
    speaker.volume = 1.0
    speaker.play(np.full(700, 0.5, np.float32), 48000)
    assert speaker._next(480).min() == 0.5
    tail = speaker._next(480)
    assert tail[219] == 0.5 and tail[220] == 0 and not speaker.busy
    speaker.play(np.ones(4800, np.float32), 48000)
    speaker.stop()
    assert speaker._next(480).max() == 0 and not speaker.busy
