"""LUK's English voice: Kokoro. The model is loaded once and stays in memory."""
import os
import re

import numpy as np
import torch
from kokoro import KModel, KPipeline

from app.speech.text import clean_for_speech, split_long

REPO = "hexgrad/Kokoro-82M"
SAMPLE_RATE = 24000


def resolve_device(wanted: str) -> str:
    if wanted == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    return wanted


class KokoroVoice:
    def __init__(self, voice: str, speed: float = 1.0, pitch: float = 1.0, device: str = "auto"):
        """pitch < 1 deepens the voice. Tempo is set by speed alone."""
        self.voice, self.speed, self.pitch = voice, speed, pitch
        self.device = resolve_device(device)
        if os.environ.get("LUK_ONLINE") != "1":
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
        model = KModel(repo_id=REPO).to(self.device).eval()
        self._pipe = KPipeline(lang_code="b", repo_id=REPO, model=model, device=self.device)
        self._pipe.load_voice(voice)

    def warm_up(self) -> None:
        """The first calls on a GPU are slow, so make them before the user speaks."""
        for text in ("Ready.", "Good evening, sir. How may I help you today?"):
            self.synthesize(text)

    def synthesize(self, text: str) -> np.ndarray:
        """Return mono float32 audio at 24 kHz."""
        text = clean_for_speech(text)
        if not re.search(r"\w", text):
            return np.zeros(0, dtype=np.float32)
        speed = self.speed / self.pitch
        chunks = []
        for part in split_long(text):
            results = self._pipe(part, voice=self.voice, speed=speed)
            chunks += [r.audio.cpu().numpy() for r in results if r.audio is not None]
        audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
        if self.device == "cuda":
            torch.cuda.empty_cache()  # the card is shared with Qwen and Whisper
        return self._shift(audio)

    def _shift(self, audio: np.ndarray) -> np.ndarray:
        if self.pitch == 1.0 or not len(audio):
            return audio.astype(np.float32)
        positions = np.arange(0, len(audio) - 1, self.pitch)
        return np.interp(positions, np.arange(len(audio)), audio).astype(np.float32)
