"""Local speech recognition with Whisper."""
import os
import sys
from importlib.util import find_spec
from pathlib import Path

import numpy as np

if sys.platform == "win32" and (torch := find_spec("torch")):  # Whisper needs the CUDA files that ship with torch, but not torch
    os.environ["PATH"] = str(Path(torch.origin).parent / "lib") + os.pathsep + os.environ["PATH"]
from faster_whisper import WhisperModel  # noqa: E402


class SpeechRecognizer:
    def __init__(self, model: str, lang: str, device: str, compute_type: str):
        self.lang = lang
        self._model = WhisperModel(model, device=device, compute_type=compute_type, cpu_threads=6)
        self.transcribe(np.zeros(16000, np.float32))  # the first run on a GPU is slow

    def transcribe(self, audio: np.ndarray) -> str:
        """audio is mono float32 at 16 kHz."""
        segments, _ = self._model.transcribe(
            audio, language=self.lang, beam_size=1, condition_on_previous_text=False, without_timestamps=True)
        # Whisper invents text for noise. Those segments score as both unlikely and speechless.
        kept = [s.text.strip() for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.7)]
        return " ".join(kept).strip()
