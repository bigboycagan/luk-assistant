"""LUK's British voice: Kyutai's Pocket TTS with its built-in voice "Peter Yearsley", on the processor. It needs no graphics memory.

The files are in models/tts-en, and app/setup.py fetches them.
"""
import re
import tempfile
import threading
from pathlib import Path

import numpy as np
import torch
from pocket_tts import TTSModel

from app.configuration.settings import ROOT
from app.speech.spell import spell
from app.speech.text import clean_for_speech

FOLDER = ROOT / "models" / "tts-en"
RATE = 24000
GAIN = 1.75  # as loud as the Kokoro voice
FIRST, PIECE = int(0.24 * RATE), int(0.4 * RATE)  # samples in the first piece and in the others
QUIET, EDGE = 0.01, int(0.03 * RATE)


class PeterVoice:
    def __init__(self, folder: Path = FOLDER):
        torch.set_num_threads(2)  # more is no faster, and the language model needs the others
        config = Path(__file__).with_name("peter.yaml").read_text(encoding="utf-8").replace("{FOLDER}", folder.resolve().as_posix())
        with tempfile.TemporaryDirectory() as place:  # the library wants a file with whole paths
            file = Path(place) / "peter.yaml"
            file.write_text(config, encoding="utf-8")
            self._model = TTSModel.load_model(config=str(file))
        self._voice = self._model.get_state_for_audio_prompt(folder / "peter_yearsley.safetensors")

    def warm_up(self) -> None:
        self.synthesize("Ready, sir.")

    def stream(self, text: str):
        """Yield the audio while it is made. Whoever closes this stops the work."""
        text = spell(clean_for_speech(text))
        if not re.search(r"\w", text):
            return
        stop, started = threading.Event(), False
        source = self._model.generate_audio_stream(self._voice, text, stop=stop)
        kept = np.zeros(0, np.float32)
        try:
            for chunk in source:
                kept = np.concatenate([kept, chunk.detach().cpu().numpy().astype(np.float32).ravel() * GAIN])
                if not started:  # the model breathes in for 0.3 s, which would only be a wait
                    loud = np.flatnonzero(np.abs(kept) > QUIET)
                    if not len(loud):
                        continue
                    kept = kept[max(0, loud[0] - EDGE) :]
                if len(kept) >= (PIECE if started else FIRST):
                    yield np.clip(kept, -1, 1)
                    kept, started = np.zeros(0, np.float32), True
            if len(kept):
                yield np.clip(kept, -1, 1)
        finally:
            stop.set()
            for _ in source:  # lets the threads of the library end
                pass

    def synthesize(self, text: str) -> np.ndarray:
        """Return mono float32 audio at 24 kHz."""
        parts = list(self.stream(text))
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)
