"""Local speech recognition with Whisper."""
import logging
import os
import re
import sys
from collections.abc import Callable
from importlib.util import find_spec
from pathlib import Path

import numpy as np

if sys.platform == "win32" and (torch := find_spec("torch")):  # Whisper needs the CUDA files that ship with torch, but not torch
    os.environ["PATH"] = str(Path(torch.origin).parent / "lib") + os.pathsep + os.environ["PATH"]
from faster_whisper import WhisperModel  # noqa: E402


log = logging.getLogger("luk")

class _Whisper(WhisperModel):
    """Remembers the last encoded audio. Encoding takes most of the time, and a title is listened for again."""

    _last: tuple | None = None

    def encode(self, features: np.ndarray):
        if self._last is None or not np.array_equal(self._last[0], features):
            self._last = features.copy(), super().encode(features)
        return self._last[1]


class SpeechRecognizer:
    def __init__(self, model: str, lang: str, device: str, compute_type: str):
        self.lang = lang
        self.names: Callable[[], list[str]] = lambda: []  # titles that the user says often, so that Whisper knows them
        self.heard = lang  # the language of the last sentence
        self._model = _Whisper(model, device=device, compute_type=compute_type, cpu_threads=6)
        self.transcribe(np.zeros(16000, np.float32))  # the first run on a GPU is slow

    def transcribe(self, audio: np.ndarray, lang: str | None = None) -> str:
        """audio is mono float32 at 16 kHz. lang is for words that are known to be in one language."""
        text = self._hear(audio, lang)
        # Whisper gets a title as a hint only when half of it was heard. Given always, it hears the title in plain noise
        if hint := next((name for name in self.names() if self._half(name, text)), None):
            again = self._write(audio, self.heard, hint)[0]
            log.info("listened again for a title")
            return again or text
        return text

    @staticmethod
    def _half(name: str, text: str) -> bool:
        """Two words of the title in a row, but not all of it."""
        wanted, words = name.lower().split(), " ".join(re.findall(r"[\w']+", text.lower()))
        return name.lower() not in words and any(f"{a} {b}" in words for a, b in zip(wanted, wanted[1:]))

    def _hear(self, audio: np.ndarray, lang: str | None) -> str:
        self.heard = lang or self.lang
        return self._write(audio, self.heard)[0]

    def _write(self, audio: np.ndarray, lang: str, hint: str = "") -> tuple[str, float]:
        """The words, and how sure Whisper is of them."""
        segments, _ = self._model.transcribe(
            audio, language=lang, beam_size=1, condition_on_previous_text=False, without_timestamps=True, hotwords=hint or None)
        # Whisper invents text for noise. Those segments score as both unlikely and speechless.
        kept = [s for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.7)]
        return " ".join(s.text.strip() for s in kept).strip(), sum(s.avg_logprob for s in kept) / len(kept) if kept else -9.0
