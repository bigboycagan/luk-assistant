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
from faster_whisper.tokenizer import Tokenizer  # noqa: E402


log = logging.getLogger("luk")

GLANCE = 8  # seconds


def once(text: str) -> str:
    """'Go back. Go back. Go ba' is 'Go back.'"""
    words = text.split()
    bare = [re.sub(r"[^\w']", "", w.lower()) for w in words]
    for start in range(len(words) - 1):
        tail = bare[start:]
        for size in range(1 if start == 0 else 2, len(tail) * 2 // 3 + 1):
            if all(a == b for a, b in zip(tail, tail[size:-1])) and tail[-size - 1].startswith(tail[-1]) and tail[-1]:
                return " ".join(words[: start + size])
    return text.strip()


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

    def readings(self, audio: np.ndarray, complete: Callable[[str], bool]) -> tuple[str, str]:
        """For Focus: what was said, and another reading of it, which one language does not have. A complete command is often clear at a glance already."""
        if len(audio) < GLANCE * 16000 and (text := self._glance(audio, complete)):
            return text, ""
        return self._write(audio, self.lang, once=True)[0], ""

    def _glance(self, audio: np.ndarray, complete: Callable[[str], bool]) -> str:
        """The words if they are a complete command, or ''. Whisper always looks at 30 seconds, most of them empty. Here it gets only a few, which
        takes a seventh of the time. It may then say a sentence again and again, so repeats are taken out, and nothing but a command is believed."""
        model = self._model
        frames = 100 * GLANCE
        features = model.feature_extractor(np.concatenate([audio, np.zeros(GLANCE * 16000 - len(audio), np.float32)]))[..., :frames]
        seen = WhisperModel.encode(model, features)
        for lang in (self.lang,):
            words = Tokenizer(model.hf_tokenizer, model.model.is_multilingual, "transcribe", lang)
            prompt = model.get_prompt(words, [], without_timestamps=True, hotwords=None)
            found = model.model.generate(seen, [prompt], beam_size=1, max_length=len(prompt) + 8 + int(6 * len(audio) / 16000))[0]
            if complete(text := once(words.decode(found.sequences_ids[0]))):
                return text
        return ""

    @staticmethod
    def _half(name: str, text: str) -> bool:
        """Two words of the title in a row, but not all of it."""
        wanted, words = name.lower().split(), " ".join(re.findall(r"[\w']+", text.lower()))
        return name.lower() not in words and any(f"{a} {b}" in words for a, b in zip(wanted, wanted[1:]))

    def _hear(self, audio: np.ndarray, lang: str | None) -> str:
        self.heard = lang or self.lang
        return self._write(audio, self.heard)[0]

    def _write(self, audio: np.ndarray, lang: str, hint: str = "", once: bool = False) -> tuple[str, float]:
        """The words, and how sure Whisper is of them. With once it does not try again when it is not content, which takes seconds."""
        extra = {"temperature": 0.0, "max_new_tokens": 100} if once else {}
        segments, _ = self._model.transcribe(
            audio, language=lang, beam_size=1, condition_on_previous_text=False, without_timestamps=True, hotwords=hint or None, **extra)
        # Whisper invents text for noise. Those segments score as both unlikely and speechless.
        kept = [s for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.7)]
        return " ".join(s.text.strip() for s in kept).strip(), sum(s.avg_logprob for s in kept) / len(kept) if kept else -9.0
