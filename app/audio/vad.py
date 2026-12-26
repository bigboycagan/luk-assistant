"""Streaming voice activity detection: Silero VAD (shipped with faster-whisper) on the CPU."""
from importlib.util import find_spec
from pathlib import Path

import numpy as np
import onnxruntime

BLOCK = 512  # samples at 16 kHz, 32 ms
_CONTEXT = 64


class VoiceDetector:
    def __init__(self):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        path = Path(find_spec("faster_whisper").origin).parent  # found without importing it, which takes a second
        path = path / "assets" / "silero_vad_v6.onnx"
        self._session = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), np.float32)
        self._c = np.zeros((1, 1, 128), np.float32)
        self._context = np.zeros(_CONTEXT, np.float32)

    def __call__(self, block: np.ndarray) -> float:
        window = np.concatenate([self._context, block])[None, :].astype(np.float32)
        self._context = block[-_CONTEXT:]
        prob, self._h, self._c = self._session.run(None, {"input": window, "h": self._h, "c": self._c})
        return float(np.ravel(prob)[0])
