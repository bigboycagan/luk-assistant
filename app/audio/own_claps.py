"""How the user's own claps sound in their room, from a short lesson. Kept are a few numbers per clap in data/claps.json, never sound."""
import logging
import time

import numpy as np

from app.memory.store import Store

log = logging.getLogger("luk")
RATE, HOP = 16000, 80
_EDGES = np.geomspace(250, 7800, 13)  # twelve bands
WANTED = 20  # single claps in a lesson, ten pairs
LONG = 150.0  # seconds after which a lesson ends by itself


def measure(sound: np.ndarray) -> np.ndarray:
    """The colour of a sharp sound and how it fades, in decibels. How loud it is does not matter."""
    levels = np.sqrt(np.mean(sound[: len(sound) // HOP * HOP].reshape(-1, HOP) ** 2, axis=1)) + 1e-6
    peak = int(np.argmax(levels[:8]))
    burst = sound[peak * HOP : peak * HOP + 480]
    power = np.abs(np.fft.rfft(burst * np.hanning(len(burst)))) ** 2 + 1e-12
    freqs = np.fft.rfftfreq(len(burst), 1 / RATE)
    bands = np.array([power[(freqs >= a) & (freqs < b)].mean() if ((freqs >= a) & (freqs < b)).any() else np.nan for a, b in zip(_EDGES, _EDGES[1:])])
    bands = np.interp(np.arange(12), np.flatnonzero(~np.isnan(bands)), bands[~np.isnan(bands)])
    colour = 10 * np.log10(bands / bands.mean())
    fade = [20 * np.log10(levels[min(peak + step, len(levels) - 1)] / levels[peak]) for step in (3, 6, 10, 14)]
    return np.concatenate([np.clip(colour, -25, 25), np.clip(fade, -30, 0)]).astype(np.float32)


class OwnClaps:
    def __init__(self, store: Store | None = None):
        self._store = store or Store("claps", {})
        self._load()

    def _load(self) -> None:
        samples = self._store.value.get("samples") or []
        self._samples = np.array(samples, np.float32) if samples else None
        self._limit = self._store.value.get("limit", 0.0)

    @property
    def known(self) -> bool:
        return self._samples is not None

    @staticmethod
    def _apart(one: np.ndarray, many: np.ndarray) -> np.ndarray:
        """The three nearest say more than one, which may itself be odd."""
        far = np.sqrt(np.mean((many - one) ** 2, axis=1))
        return np.sort(far)[:3].mean()

    def is_mine(self, sound: np.ndarray) -> bool:
        return self.known and float(self._apart(measure(sound), self._samples)) <= self._limit

    def learn(self, marks: list[np.ndarray]) -> int:
        """Keep the claps that belong together. Returns how many, or 0 if there is no clear picture."""
        marks = np.array(marks, np.float32)
        if len(marks) < 8:
            return 0
        far = np.array([self._apart(m, np.delete(marks, i, 0)) for i, m in enumerate(marks)])
        kept = marks[far <= max(np.median(far) * 1.8, 3.0)]  # without a cough or a chair in between
        far = np.array([self._apart(m, np.delete(kept, i, 0)) for i, m in enumerate(kept)])
        if len(kept) < 8 or np.median(far) > 9:
            return 0
        self._store.set({"samples": [[round(float(x), 2) for x in m] for m in kept], "limit": round(float(min(far.max() * 1.15, np.median(far) * 1.9)), 2)})
        self._load()
        log.info("learned %d of %d claps, they lie %.1f dB apart, limit %.1f", len(kept), len(marks), float(np.median(far)), self._limit)
        return len(kept)

    def reinforce(self, sounds: list[np.ndarray]) -> int:
        """Let claps that were already accepted refresh the profile, so it drifts with the room and the person over time.

        Only sounds that already match are taken in, and the matching limit is never loosened, so this can tighten the
        picture but never open it up. The sample count stays fixed: each new clap replaces the one most like it.
        """
        if not self.known or not sounds:
            return 0
        taken = 0
        for sound in sounds:
            mark = measure(sound)
            if float(self._apart(mark, self._samples)) > self._limit:
                continue  # not clearly the user's own clap: leave the profile untouched
            near = int(np.argmin(np.sqrt(np.mean((self._samples - mark) ** 2, axis=1))))
            self._samples[near] = mark
            taken += 1
        if taken:
            self._store.set({"samples": [[round(float(x), 2) for x in m] for m in self._samples], "limit": round(float(self._limit), 2)})
        return taken

    def forget(self) -> None:
        self._store.set({})
        self._load()


class ClapLesson:
    """Collects sharp sounds while the user claps from different spots."""

    def __init__(self):
        self.marks: list[np.ndarray] = []
        self._begun = self._last = time.monotonic()

    def hear(self, sounds: list[np.ndarray]) -> None:
        for sound in sounds[:1]:  # the same clap in several microphones is one clap, and the first ear is the one that counts
            if time.monotonic() - self._last > 0.1:
                self.marks.append(measure(sound))
                self._last = time.monotonic()

    @property
    def over(self) -> bool:
        return len(self.marks) >= WANTED and time.monotonic() - self._last > 1.0 or time.monotonic() - self._begun > LONG
