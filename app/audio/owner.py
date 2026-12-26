"""Recognise the user by voice. A voice can be imitated or played back, so this never replaces the question before a risky action.

What is kept is a list of numbers per sentence in data/voice.json, from which no speech can be made again."""
import difflib
import logging
import re
import threading
from pathlib import Path

import numpy as np

from app.memory.store import Store

log = logging.getLogger("luk")
MODEL = Path(__file__).parents[2] / "models" / "speaker" / "campplus.onnx"
SENTENCES = {
    "en": ["Good evening, it is good to be back at my desk.", "Open my project and show me what is left to do.", "The weather was cold today, but the coffee was hot.",
           "Remind me tomorrow morning to finish the first chapter.", "Play something quiet while I write the next program."],
}
SHORT = 1.1  # seconds of speech below which a voice is hard to tell


def spoken(audio: np.ndarray) -> np.ndarray:
    """The loud parts, without the pauses."""
    frames = audio[: len(audio) // 320 * 320].reshape(-1, 320)
    if not len(frames):
        return audio
    level = np.sqrt((frames**2).mean(axis=1))
    return frames[level > max(level.max() * 0.03, 1e-4)].reshape(-1)


class Owner:
    def __init__(self, store: Store | None = None, embed=None):
        self._store = store or Store("voice", {})
        self._embed = embed or self._measure
        self._extractor, self._lock = None, threading.Lock()

    @property
    def known(self) -> bool:
        return bool(self._store.value.get("samples"))

    def _measure(self, audio: np.ndarray) -> np.ndarray:
        import sherpa_onnx

        with self._lock:
            if not self._extractor:
                if not MODEL.exists():
                    raise FileNotFoundError(f"The model for recognising voices is missing: {MODEL}. Run app/setup.py.")
                self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(MODEL), num_threads=2))
            stream = self._extractor.create_stream()
            stream.accept_waveform(16000, audio)
            stream.input_finished()
            return np.array(self._extractor.compute(stream), np.float32)

    def print_of(self, audio: np.ndarray) -> np.ndarray:
        found = self._embed(spoken(audio))
        return found / (np.linalg.norm(found) + 1e-9)

    def learn(self, prints: list[np.ndarray]) -> bool:
        """Keep these samples if they are clearly one voice. The limit comes from how alike they are."""
        alike = [float(self._centre([p for p in prints if p is not one]) @ one) for one in prints]
        log.info("voice samples agree: %s", ", ".join(f"{a:.2f}" for a in alike))
        if min(alike) < 0.45:
            return False
        limit = float(np.clip(min(alike) - 0.15, 0.42, 0.6))
        self._store.set({"samples": [[round(float(x), 5) for x in p] for p in prints], "limit": limit})
        return True

    def forget(self) -> None:
        self._store.set({})

    @staticmethod
    def _centre(prints: list[np.ndarray]) -> np.ndarray:
        middle = np.mean(prints, axis=0)
        return middle / (np.linalg.norm(middle) + 1e-9)

    def is_speaking(self, audio: np.ndarray) -> bool:
        """True if this is the user. A word such as 'yes' says less about a voice, so it has a lower limit."""
        voice = spoken(audio)
        centre = self._centre([np.array(s, np.float32) for s in self._store.value["samples"]])
        score = float(centre @ self.print_of(audio))
        limit = self._store.value["limit"] - (0.17 if len(voice) < SHORT * 16000 else 0)
        log.info("voice: %.2f, needs %.2f, %.1f s", score, limit, len(voice) / 16000)
        return score >= limit


class Lesson:
    """The user repeats five sentences."""

    def __init__(self, owner: Owner, lang: str):
        self._owner, self._sentences, self._prints, self._misses = owner, SENTENCES[lang], [], 0

    @property
    def sentence(self) -> str:
        return self._sentences[len(self._prints)]

    def hear(self, text: str, audio: np.ndarray) -> str:
        """'next', 'again', 'done' or 'failed'"""
        plain = [re.sub(r"[^\w ]", "", t.lower()) for t in (text, self.sentence)]
        if difflib.SequenceMatcher(None, *plain).ratio() < 0.6 or len(spoken(audio)) < 1.0 * 16000:
            self._misses += 1
            return "failed" if self._misses >= 6 else "again"
        self._prints.append(self._owner.print_of(audio))
        if len(self._prints) < len(self._sentences):
            return "next"
        return "done" if self._owner.learn(self._prints) else "failed"
