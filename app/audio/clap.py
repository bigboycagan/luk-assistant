"""Clap detection from the shape of the sound: a sharp start, a broad spectrum and a fast fade.

A pair of claps is only believed after a short wait, when it is clear that nothing else follows. Typing, a drum or
applause goes on, and a knock on the desk is rarely clean. In doubt the answer is UNSURE, and LUK stays silent.
"""
import logging

import numpy as np

from app.audio.own_claps import OwnClaps

log = logging.getLogger("luk")

RATE, HOP = 16000, 80  # 5 ms
WATCH = 24  # hops examined after a start: 120 ms
SETTLE = 0.3  # seconds of calm that must follow the last clap
ANY_PACE = 1.5  # the longest gap when the user wants every pace to count
MIN_GAP = 0.15  # two claps closer than this are one sound heard twice (an echo, a ring, a double keystroke), not a pair
BEFORE = 1.2  # seconds before the first clap in which other knocks speak against it
SAME = 0.08  # seconds within which two microphones hear one and the same sound
CLAP, UNSURE = "clap", "unsure"

Sound = tuple[float, float, bool]  # when, how loud, and whether it was a clap


class ClapDetector:
    """Feed raw microphone audio, before noise suppression, which would remove claps."""

    def __init__(self, claps: int = 2, max_gap: float = 0.8, own: OwnClaps | None = None):
        self.own = own
        self.sharp: list[np.ndarray] = []  # the sounds of the last call that could be claps in a difficult room
        self.claps, self.max_gap = claps, max_gap  # max_gap: seconds between two claps of a pair
        self._floor, self._previous = 1e-3, [0.0, 0.0, 0.0]
        self._watch: list[np.ndarray] | None = None
        self._rest = np.zeros(0, np.float32)
        self._time = self._onset = 0.0
        self._heard: list[Sound] = []
        self._crowd = -9.0  # when the last of many sounds was heard
        self.new: list[Sound] = []  # sharp sounds of the last call

    def __call__(self, audio: np.ndarray) -> str:
        """Return CLAP, UNSURE or ''."""
        audio = np.concatenate([self._rest, audio])
        whole = len(audio) // HOP * HOP
        self._rest = audio[whole:]
        result, self.new, self.sharp = "", [], []
        for hop in audio[:whole].reshape(-1, HOP):
            self._time += HOP / RATE
            self._hop(hop)
            result = self._judge() or result
        return result

    def _hop(self, hop: np.ndarray) -> None:
        level = float(np.sqrt(np.mean(hop**2)))
        if self._watch is not None:
            self._watch.append(hop.copy())
            if len(self._watch) >= WATCH:
                sound, self._watch = np.concatenate(self._watch), None
                loud = float(20 * np.log10(np.sqrt(np.mean(sound[: 4 * HOP] ** 2)) + 1e-9))
                if self.own and self.own.known:  # the lesson is the judge: it knows the user's own claps and rejects keyboard and dishes
                    clap = self._could_be(sound) and self.own.is_mine(sound)
                    if self._could_be(sound):
                        self.sharp.append(sound)
                else:
                    clap = self._is_clap(sound)
                    if self._could_be(sound):
                        self.sharp.append(sound)
                self._heard.append((self._onset, loud, clap))
                self.new.append(self._heard[-1])
                if clap:
                    log.info("one clap, %.0f dBFS", loud)
        elif level > 0.012 and level > 6 * self._floor and level > 5 * min(self._previous):
            self._watch, self._onset = [hop.copy()], self._time
        else:
            self._floor += (level - self._floor) * (0.02 if level < 4 * self._floor else 0.002)
            self._floor = max(self._floor, 1e-4)
        self._previous = [*self._previous[1:], level]

    def _judge(self) -> str:
        if not self._heard or self._watch is not None or self._time - self._heard[-1][0] < WATCH * HOP / RATE + SETTLE:
            return ""
        # Calm since the last sharp sound. Take the group of sounds that ended with it.
        group = [self._heard[-1]]
        for sound in reversed(self._heard[:-1]):
            if group[0][0] - sound[0] > (self.max_gap if len(group) < self.claps else BEFORE):
                break
            group.insert(0, sound)
        if group[0][0] - self._crowd < BEFORE:  # applause has gaps, and two of its claps are not a call
            self._crowd, self._heard = group[-1][0], []
            return UNSURE
        claps = [s for s in group if s[2]]
        loudest = max((s[1] for s in claps), default=0.0)
        if len(strong := [s for s in claps if s[1] > loudest - 14]) >= self.claps:
            group, claps = [s for s in group if s in strong or not s[2]], strong  # a faint tick beside real claps says nothing
        if len(claps) < self.claps:
            if self._time - self._heard[-1][0] > self.max_gap:  # too late for another one
                self._heard = []
            return ""
        spans = [b[0] - a[0] for a, b in zip(claps, claps[1:])]
        if spans and min(spans) < MIN_GAP:  # bunched too tightly to be separate hand claps
            self._heard = []
            return ""
        self._heard = []
        if len(group) > self.claps + 1:
            self._crowd = group[-1][0]
        levels = [s[1] for s in claps]
        if len(group) > self.claps + 1 or max(levels) - min(levels) > 14:  # one more is allowed: an echo, or a third clap
            log.info("claps, but not clearly: %d sharp sounds, %d of them claps, %.0f dB apart", len(group), len(claps), max(levels) - min(levels))
            return UNSURE
        return CLAP

    @staticmethod
    def _could_be(sound: np.ndarray) -> bool:
        """Wide enough for a clap from another room or with an echo."""
        levels = np.sqrt(np.mean(sound.reshape(-1, HOP) ** 2, axis=1))
        peak = int(np.argmax(levels))
        return peak <= 6 and levels[peak + 8 : peak + 14].mean() < 0.5 * levels[peak] and levels[-5:].mean() < 0.4 * levels[peak]

    @staticmethod
    def _is_clap(sound: np.ndarray) -> bool:
        levels = np.sqrt(np.mean(sound.reshape(-1, HOP) ** 2, axis=1))
        peak = int(np.argmax(levels))
        if peak > 3:  # a clap reaches full strength within 20 ms
            return False
        if levels[peak + 8 : peak + 14].mean() > 0.3 * levels[peak]:  # mostly gone 40 to 70 ms later
            return False
        if levels[-5:].mean() > 0.2 * levels[peak]:  # and quiet by 100 ms, unlike a syllable
            return False
        burst = sound[peak * HOP : peak * HOP + 320]
        power = np.abs(np.fft.rfft(burst * np.hanning(len(burst)))) ** 2 + 1e-12
        freqs = np.fft.rfftfreq(len(burst), 1 / RATE)
        high = power[freqs > 1000].sum() / power.sum()
        band = power[(freqs > 500) & (freqs < 7000)]
        flatness = float(np.exp(np.mean(np.log(band))) / np.mean(band))
        return high > 0.45 and flatness > 0.12


class Claps(ClapDetector):
    """Several microphones that listen for the same claps. Any of them will do, and so will all of them together:
    a headset may catch only the first clap of a pair and the laptop only the second."""

    def __init__(self, claps: int = 2, own: OwnClaps | None = None):
        super().__init__(claps, own=own)
        self._ears: list[ClapDetector] = []

    def __call__(self, microphones: list[np.ndarray]) -> str:
        while len(self._ears) < len(microphones):
            self._ears.append(ClapDetector(self.claps, own=self.own))
        for ear in self._ears:
            ear.max_gap = self.max_gap
        results = [ear(audio) for ear, audio in zip(self._ears, microphones)]
        self.sharp = [sound for ear in self._ears for sound in ear.sharp]
        self._time = max((ear._time for ear in self._ears), default=0.0)
        for sound in sorted(s for ear in self._ears for s in ear.new):
            self._add(sound)
        self._watch = next((ear._watch for ear in self._ears if ear._watch is not None), None)
        together = self._judge()
        if CLAP not in (*results, together):
            return UNSURE if UNSURE in (*results, together) else ""
        self._heard = []
        for ear in self._ears:
            ear._heard = []
        return CLAP

    def _add(self, sound: Sound) -> None:
        for i, known in enumerate(self._heard):
            if abs(known[0] - sound[0]) <= SAME:
                self._heard[i] = (known[0], max(known[1], sound[1]), known[2] or sound[2])
                return
        self._heard = sorted([*self._heard, sound])
