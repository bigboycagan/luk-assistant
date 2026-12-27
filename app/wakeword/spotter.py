"""Wake word: a 3 MB keyword model on the CPU, independent of Whisper and Qwen."""
from collections import deque
from pathlib import Path

import numpy as np
import sentencepiece
import sherpa_onnx

FOLDER = Path(__file__).parents[2] / "models" / "kws" / "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"
# phrase, boost, threshold. The model spells by sound, so "LUK" needs its likely English spellings.
# "LOOK" alone would fire in normal speech, so it only counts after "HEY".
PHRASES = [
    ("HEY LUKE", 2.0, 0.15), ("HEY LOOK", 1.5, 0.2), ("HEY LUCK", 1.5, 0.2), ("HEY LUC", 1.5, 0.2),
    ("LUKE", 1.5, 0.3),
    ("DADDY'S HOME", 2.5, 0.08), ("DADDY IS HOME", 2.0, 0.1), ("DADDIES HOME", 2.0, 0.08), ("DADDY HOME", 2.0, 0.1), ("DADDY'S BACK", 2.0, 0.1),
    ("HEY FOCUS", 2.0, 0.15), ("HEY FOLKS", 1.5, 0.25),
]
ARRIVAL = "DADDY"  # how the phrases begin that greet LUK instead of calling it
FOCUS = "HEY_FO"  # and those that call Focus


class WakeWord:
    def __init__(self, folder: Path = FOLDER):
        if not folder.exists():
            raise FileNotFoundError(f"The wake word model is missing: {folder}. See README, 'Install from scratch'.")
        pieces = sentencepiece.SentencePieceProcessor(model_file=str(folder / "bpe.model"))
        lines = [f"{' '.join(pieces.encode(p, out_type=str))} :{boost} #{threshold} @{p.replace(' ', '_')}"
                 for p, boost, threshold in PHRASES]
        keywords = folder / "luk_keywords.txt"
        keywords.write_text("\n".join(lines) + "\n", encoding="utf-8")
        name = "{}-epoch-12-avg-2-chunk-16-left-64.int8.onnx"
        self._spotter = sherpa_onnx.KeywordSpotter(
            tokens=str(folder / "tokens.txt"), encoder=str(folder / name.format("encoder")),
            decoder=str(folder / name.format("decoder").replace(".int8", "")), joiner=str(folder / name.format("joiner")),
            keywords_file=str(keywords), num_threads=1,
        )
        self._stream = self._spotter.create_stream()
        self._recent: deque[np.ndarray] = deque(maxlen=12)  # 0.4 s, so that the first sound is not lost
        self._quiet = 0  # blocks without speech

    def __call__(self, block: np.ndarray, speech: float = 0.0) -> str:
        """Feed 16 kHz audio and how likely it is speech. Returns the phrase when one has just been heard, else ''.

        After a long silence the model misses the next words now and then, so each time someone begins to speak it starts afresh."""
        self._recent.append(block)
        if speech >= 0.4:
            if self._quiet >= 15:
                self._stream = self._spotter.create_stream()
                block = np.concatenate([np.zeros(8000, np.float32), *self._recent])
            self._quiet = 0
        elif speech < 0.1:
            self._quiet += 1
        self._stream.accept_waveform(16000, block)
        found = ""
        while self._spotter.is_ready(self._stream):
            self._spotter.decode_stream(self._stream)
            if result := self._spotter.get_result(self._stream):
                found = result
                self._spotter.reset_stream(self._stream)
        return found
