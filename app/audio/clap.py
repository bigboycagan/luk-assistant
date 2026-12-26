"""Clap detection from the shape of the sound: a sharp start, a broad spectrum and a fast fade.

A pair of claps is only believed after a short wait, when it is clear that nothing else follows. Typing, a drum or
applause goes on, and a knock on the desk is rarely clean. In doubt the answer is UNSURE, and LUK stays silent.
"""
import logging

import numpy as np

log = logging.getLogger("luk")

RATE, HOP = 16000, 80  # 5 ms
WATCH = 24  # hops examined after a start: 120 ms
SETTLE = 0.3  # seconds of calm that must follow the last clap
BEFORE = 1.2  # seconds before the first clap in which other knocks speak against it
CLAP, UNSURE = "clap", "unsure"


class ClapDetector:
    """Feed raw microphone audio, before noise suppression, which would remove claps."""

    def __init__(self, claps: int = 2, max_gap: float = 0.8):
        self.claps, self._max_gap = claps, max_gap
        self._floor, self._previous = 1e-3, [0.0, 0.0, 0.0]
        self._watch: list[np.ndarray] | None = None
        self._rest = np.zeros(0, np.float32)
        self._time = self._onset = 0.0
        self._heard: list[tuple[float, float, bool]] = []  # every sharp sound: (time, level, was it a clap)

    def __call__(self, audio: np.ndarray) -> str:
        """Return CLAP, UNSURE or ''."""
        audio = np.concatenate([self._rest, audio])
        whole = len(audio) // HOP * HOP
        self._rest = audio[whole:]
        result = ""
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
                clap = self._is_clap(sound)
                self._heard.append((self._onset, loud, clap))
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
            if group[0][0] - sound[0] > (self._max_gap if len(group) < self.claps else BEFORE):
                break
            group.insert(0, sound)
        claps = [s for s in group if s[2]]
        if len(claps) < self.claps:
            if self._time - self._heard[-1][0] > self._max_gap:  # too late for another one
                self._heard = []
            return ""
        self._heard = []
        levels = [s[1] for s in claps]
        if len(group) > self.claps + 1 or max(levels) - min(levels) > 14:  # one more is allowed: an echo, or a third clap
            log.info("claps, but not clearly: %d sharp sounds, %d of them claps, %.0f dB apart", len(group), len(claps), max(levels) - min(levels))
            return UNSURE
        return CLAP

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
