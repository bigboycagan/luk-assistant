"""The song keeps its loudness while LUK speaks. Runs the speaker's mixer without a sound device."""
import threading

import numpy as np

from app.audio.devices import OUT_FRAME, Speaker


def test_speech_does_not_lower_the_song():
    speaker = Speaker.__new__(Speaker)
    speaker._ready = lambda: None
    speaker._canceller, speaker.volume, speaker._lock = None, 1.0, threading.Lock()
    speaker._pending, speaker._offset, speaker.queued, speaker.played, speaker.level = [], 0, 0, 0, 0.0
    speaker._music, speaker._music_offset, speaker.music_ahead = [], 0, 0
    speaker._music_gain = speaker._music_goal = 1.0
    t = np.arange(48000 * 2) / 48000
    song = np.repeat((0.09 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)[:, None], 2, axis=1)
    speaker.add_music(song)
    speaker.play((0.09 * np.sin(2 * np.pi * 1500 * t[:48000])).astype(np.float32), 48000)
    blocks = []
    for _ in range(200):
        out = np.zeros((OUT_FRAME, 2), np.float32)
        speaker._callback(out, OUT_FRAME, None, None)
        blocks.append(out[:, 0])
    audio = np.concatenate(blocks)

    def tone(part, hz):
        return 2 * abs(np.mean(part * np.exp(-2j * np.pi * hz * np.arange(len(part)) / 48000)))

    with_speech, alone = audio[:48000], audio[48000:]
    assert abs(tone(with_speech, 300) - tone(alone, 300)) < 0.002
    assert abs(tone(with_speech, 1500) - tone(with_speech, 300)) < 0.002
