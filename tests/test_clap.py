"""Clap detection on synthetic sounds. Real claps still need a real room."""
import numpy as np
import pytest

from app.audio.clap import CLAP, UNSURE, ClapDetector

RATE = 16000


def clap(rng, strength=0.5, decay=0.012):
    n = int(0.15 * RATE)
    t = np.arange(n) / RATE
    noise = rng.normal(0, 1, n)
    noise = noise - np.convolve(noise, np.ones(8) / 8, "same") * 0.8  # little bass, like a clap
    room = rng.normal(0, 0.08, n) * np.exp(-t / 0.03)
    return (strength * (noise * np.exp(-t / decay) + room)).astype(np.float32)


def scene(events, seconds=4.0, seed=0):
    rng = np.random.default_rng(seed)
    audio = rng.normal(0, 0.002, int(seconds * RATE)).astype(np.float32)
    for at, sound in events:
        i = int(at * RATE)
        audio[i : i + len(sound)] += sound
    return audio


def results(audio, claps=2):
    detector = ClapDetector(claps)
    return [r for i in range(0, len(audio) - 512, 512) if (r := detector(audio[i : i + 512]))]


def count(audio, claps=2):
    return results(audio, claps).count(CLAP)


@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("gap", [0.25, 0.4, 0.65])
def test_two_claps(seed, gap):
    rng = np.random.default_rng(seed)
    assert count(scene([(1.5, clap(rng, 0.15 + 0.08 * seed)), (1.5 + gap, clap(rng, 0.2 + 0.05 * seed))], seed=seed)) == 1


def test_one_clap_is_not_enough_unless_asked():
    rng = np.random.default_rng(1)
    assert count(scene([(1.5, clap(rng))])) == 0
    assert count(scene([(1.5, clap(rng))]), claps=1) == 1


def test_slow_claps_do_not_count():
    rng = np.random.default_rng(1)
    assert count(scene([(1.0, clap(rng)), (2.5, clap(rng))])) == 0


def test_thuds_and_tones_do_not_count():
    t = np.arange(int(0.2 * RATE)) / RATE
    thud = (0.6 * np.sin(2 * np.pi * 90 * t) * np.exp(-t / 0.03)).astype(np.float32)
    ping = (0.6 * np.sin(2 * np.pi * 1800 * t) * np.exp(-t / 0.02)).astype(np.float32)
    assert count(scene([(1.0, thud), (1.4, thud)])) == 0
    assert count(scene([(1.0, ping), (1.4, ping)])) == 0


def test_steady_noise_does_not_count():
    assert count(np.random.default_rng(0).normal(0, 0.2, 4 * RATE).astype(np.float32)) == 0


def test_three_claps_still_count_once_but_applause_does_not():
    rng = np.random.default_rng(3)
    assert results(scene([(1.0 + 0.35 * i, clap(rng, 0.3)) for i in range(3)])) == [CLAP]
    assert count(scene([(1.0 + 0.3 * i, clap(rng, 0.3)) for i in range(8)], seconds=5)) == 0


def test_typing_does_not_count():
    """Keys are quieter and shorter than claps, but some look like one. They come in a stream."""
    rng = np.random.default_rng(4)
    for seed in range(6):
        times = 0.6 + np.cumsum(np.random.default_rng(seed).uniform(0.13, 0.32, 14))
        assert count(scene([(t, clap(rng, rng.uniform(0.05, 0.12), 0.006)) for t in times], seconds=6, seed=seed)) == 0


def test_very_uneven_sounds_are_unsure():
    rng = np.random.default_rng(5)
    assert results(scene([(1.0, clap(rng, 0.6)), (1.4, clap(rng, 0.06))])) == [UNSURE]
