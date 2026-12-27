"""How often are pairs of claps heard, and other sounds taken for them? Made-up rooms and sounds, so it says little about a real room.   python tests/clap_rates.py"""
import logging
import os
import sys
import tempfile

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-claps-")
sys.path.insert(0, ".")
import numpy as np  # noqa: E402

from app.audio.clap import ANY_PACE, CLAP, ClapDetector  # noqa: E402
from app.audio.own_claps import OwnClaps, measure  # noqa: E402

R = 16000
logging.disable(logging.CRITICAL)


def room(sound, rng, far):
    """far 0 is beside the microphone, 1 is the door."""
    n = int(0.35 * R)
    echo = rng.normal(0, 1, n) * np.exp(-np.arange(n) / R / 0.07) * 0.035 * far
    echo[0] = 1
    out = np.convolve(sound, echo)
    if far > 0.4:
        out = np.convolve(out, [0.25 * far, 1 - 0.5 * far, 0.25 * far], "same")
    return out * (1 - 0.8 * far)


def noise(rng, seconds, low, high):
    x = np.fft.rfft(rng.normal(0, 1, int(seconds * R)))
    f = np.fft.rfftfreq(int(seconds * R), 1 / R)
    x[(f < low) | (f > high)] = 0
    y = np.fft.irfft(x, int(seconds * R))
    return y / (np.abs(y).max() + 1e-9)


def fade(x, t):
    return x * np.exp(-np.arange(len(x)) / R / t)


def clap(rng, tone):
    n = int(0.12 * R)
    body = noise(rng, 0.12, tone * 0.5, tone * 3.2) + 0.35 * noise(rng, 0.12, 300, 7500)
    return fade(body, rng.uniform(0.007, 0.012))[:n] * rng.uniform(0.35, 0.8)


def tones(rng, freqs, t, seconds):
    x = np.arange(int(seconds * R)) / R
    return sum(np.sin(2 * np.pi * f * x + rng.uniform(0, 6)) for f in freqs) / len(freqs) * np.exp(-x / t)


OTHER = {
    "dishes": lambda g: tones(g, g.uniform(1500, 6500, 5), g.uniform(0.02, 0.08), 0.3) * 0.7 + fade(noise(g, 0.3, 1500, 7800), 0.004) * 0.3,
    "door": lambda g: tones(g, g.uniform(60, 220, 4), 0.05, 0.4) * 0.8 + fade(noise(g, 0.4, 100, 2500), 0.015) * 0.4,
    "knock": lambda g: tones(g, g.uniform(200, 900, 4), 0.015, 0.2) * 0.7 + fade(noise(g, 0.2, 200, 3000), 0.005) * 0.3,
    "key": lambda g: fade(noise(g, 0.08, 1500, 7800), 0.004) * 0.12 + 0,
    "laugh": lambda g: tones(g, g.uniform(180, 420) * np.arange(1, 9), 0.06, 0.18) * np.minimum(1, np.arange(int(0.18 * R)) / R / 0.02) * 0.6,
    "snap": lambda g: fade(noise(g, 0.1, 1800, 4200), 0.004) * 0.4,
    "snare": lambda g: fade(noise(g, 0.25, 200, 7500), 0.045) * 0.6 + tones(g, [190, 330], 0.04, 0.25) * 0.4,
}


def heard(events, rng, own, talk=0.0):
    seconds = events[-1][0] + 2.2
    audio = rng.normal(0, 0.0015, int(seconds * R))
    if talk:
        t = np.arange(len(audio)) / R
        audio += talk * np.maximum(0, np.sin(2 * np.pi * 3.1 * t)) * sum(np.sin(2 * np.pi * 140 * k * t) / k for k in range(1, 12)) / 3
    for at, sound in events:
        i = int(at * R)
        audio[i : i + len(sound)] += sound[: len(audio) - i]
    d = ClapDetector(2, ANY_PACE, own)
    audio = np.clip(audio, -1, 1).astype(np.float32)
    return any(d(audio[i : i + 512]) == CLAP for i in range(0, len(audio) - 511, 512))


def rates(own, tone=1500, n=60):
    g = np.random.default_rng(11)
    row = {}
    for name, far, talk in (("near", 0.1, 0), ("room", 0.55, 0), ("door", 1.0, 0), ("talk", 0.4, 0.03)):
        row[name] = sum(heard([(1.5, room(clap(g, tone), g, far)), (1.5 + g.uniform(0.2, 1.2), room(clap(g, tone), g, far))], g, own, talk) for _ in range(n)) / n
    for name, make in OTHER.items():
        row["!" + name] = sum(heard([(1.5, room(make(g), g, 0.3)), (1.5 + g.uniform(0.2, 1.2), room(make(g), g, 0.3))], g, own) for _ in range(n)) / n
    row["!mixed"] = sum(heard([(1.5, room(list(OTHER.values())[g.integers(7)](g), g, 0.3)), (1.5 + g.uniform(0.2, 1.2), room(list(OTHER.values())[g.integers(7)](g), g, 0.3))], g, own) for _ in range(n)) / n
    row["!applause"] = sum(heard([(at, room(clap(g, g.uniform(900, 2600)), g, 0.5)) for at in 1.5 + np.cumsum(g.uniform(0.06, 0.3, 25))], g, own) for _ in range(20)) / 20
    return row


def taught(tone=1500):
    g = np.random.default_rng(5)
    own, d, marks = OwnClaps(), ClapDetector(2), []
    for k in range(20):
        audio = g.normal(0, 0.0015, R)
        s = room(clap(g, tone), g, (0.1, 0.55, 1.0)[k % 3])
        audio[4000 : 4000 + len(s)] += s
        d(audio.astype(np.float32))
        marks += [measure(x) for x in d.sharp[:1]]
    print("lesson:", own.learn(marks), "of", len(marks), "limit", own._limit)
    return own


if __name__ == "__main__":
    for label, own in (("general rule", None), ("after the lesson", taught())):
        print(label, {k: round(v, 2) for k, v in rates(own).items()})
