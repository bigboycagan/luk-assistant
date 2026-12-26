"""The wake word after silences of any length, with a synthetic voice."""
from pathlib import Path

import numpy as np
import pytest

from app.audio.vad import VoiceDetector
from app.wakeword.spotter import FOLDER, WakeWord

CLIP = Path(__file__).with_name("hey_luke.npy")
pytestmark = pytest.mark.skipif(not FOLDER.exists(), reason="needs the wake word model")


@pytest.mark.parametrize("quiet", [0.3, 2.1, 5.0, 25.0, 30.0, 30.02, 40.01])
def test_the_wake_word_is_heard_after_a_silence(quiet):
    noise = np.random.default_rng(1).normal(0, 1.4e-5, int(quiet * 16000)).astype(np.float32)
    sound = np.concatenate([noise, np.load(CLIP).astype(np.float32) / 32768, np.zeros(16000, np.float32)])
    wake, voice = WakeWord(), VoiceDetector()
    blocks = [sound[i : i + 512] for i in range(0, len(sound) - 512, 512)]
    assert any([wake(block, voice(block)) for block in blocks])
