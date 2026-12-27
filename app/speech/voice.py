"""LUK's voice: Peter, or Kokoro.

LUK's own short lines are kept on disk after the first time, so LUK can answer a clap before any model is ready.
"""
import gc
import hashlib
import logging
import sys
import threading
import time
from concurrent.futures import Future
from pathlib import Path

import numpy as np

from app.assistant.manners import FIXED
from app.configuration.settings import ROOT, Settings

log = logging.getLogger("luk")
RATE = 24000
FOLDER = ROOT / "data" / "voice"
PETER = ROOT / "models" / "tts-en"


class Voice:
    def __init__(self, settings: Settings, folder: Path = FOLDER):
        self._settings, self._folder = settings, folder
        self._loaded: dict[str, Future] = {}
        self._loading = threading.Lock()
        self._one = threading.Lock()  # a model speaks one sentence at a time
        self._fixed = {lang: set(lines) for lang, lines in FIXED.items()}

    @property
    def _peter(self) -> bool:
        """Kokoro speaks if the files of the other voice are missing."""
        return self._settings.english_voice != "kokoro" and all((PETER / name).exists() for name in ("model.safetensors", "peter_yearsley.safetensors", "tokenizer.json"))

    def _key(self, lang: str) -> str:
        s = self._settings
        english = "peter 1" if self._peter else f"{s.voices['en']}|{s.voice_speed}|{s.voice_pitch}"
        return english

    def _file(self, text: str, lang: str) -> Path:
        return self._folder / f"{lang}-{hashlib.sha1(f'{self._key(lang)}|{text}'.encode()).hexdigest()[:16]}.npy"

    def ready(self, lang: str) -> bool:
        return lang in self._loaded and self._loaded[lang].done()

    def load(self, lang: str) -> None:
        """Blocks, so call it from a worker."""
        self._engine(lang)

    def _engine(self, lang: str):
        """The model. The first caller loads it, and others wait for that."""
        with self._loading:
            future = self._loaded.get(lang)
            first = future is None
            if first:
                future = self._loaded[lang] = Future()
        if not first:
            return future.result()
        try:
            engine = self._make(lang)
            engine.warm_up()
        except Exception as error:
            del self._loaded[lang]
            future.set_exception(error)
            raise
        future.set_result(engine)
        return engine

    def _make(self, lang: str):
        s = self._settings
        if self._peter:
            from app.speech.tts_en import PeterVoice

            return PeterVoice(PETER)
        if s.english_voice != "kokoro":
            log.warning("voice: the files in %s are missing, so Kokoro speaks. Run app/setup.py", PETER)
        from app.speech.tts import KokoroVoice

        return KokoroVoice(s.voices["en"], s.voice_speed, s.voice_pitch, s.tts_device)

    def renew(self) -> None:
        """Load English anew, after another voice was chosen for it. Blocks."""
        with self._one:  # not in the middle of a sentence
            self._loaded.pop("en", None)
        gc.collect()
        if "torch" in sys.modules:
            sys.modules["torch"].cuda.empty_cache()
        self._engine("en")

    def synthesize(self, text: str, lang: str = "en") -> np.ndarray:
        """Mono float32 at 24 kHz."""
        fixed = text in self._fixed[lang]
        file = self._file(text, lang) if fixed else None
        if file and file.exists():
            return np.load(file).astype(np.float32) / 32767
        engine = self._engine(lang)
        with self._one:
            audio = engine.synthesize(text)
        if file and len(audio):
            self._folder.mkdir(parents=True, exist_ok=True)
            np.save(file, (np.clip(audio, -1, 1) * 32767).astype(np.int16))
        return audio

    def stream(self, text: str, lang: str = "en"):
        """The audio of one sentence in pieces, as soon as each is ready."""
        engine = None if text in self._fixed[lang] else self._engine(lang)
        if not hasattr(engine, "stream"):  # a line from the disk, or Kokoro, which makes a sentence at once
            yield self.synthesize(text, lang)
            return
        with self._one:
            yield from engine.stream(text)

    def prepare_lines(self, lang: str, busy) -> None:
        """Speak LUK's own lines once into files, while busy() is False."""
        missing = [line for line in FIXED[lang] if not self._file(line, lang).exists()]
        for line in missing:
            while busy():
                time.sleep(1)
            if not self.ready(lang):
                return
            self.synthesize(line, lang)
        if missing:
            log.info("voice: %d lines prepared for %s", len(missing), lang)
