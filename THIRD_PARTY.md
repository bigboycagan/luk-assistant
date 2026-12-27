# What LUK uses from others

LUK's own code is under the MIT licence (see `LICENSE`). None of the models and libraries below is in this repository. Setup downloads
them from their makers, and each stays under its own licence.

| Part | Licence |
| --- | --- |
| Qwen 3.5 9B, through Ollama | Apache 2.0, Ollama MIT |
| Qwen4 35B A3B, GGUF by ISTA-DASLab (Mark, optional) | Apache 2.0 |
| llama.cpp (Mark, optional) | MIT, with NVIDIA's CUDA runtime files under NVIDIA's terms |
| Whisper, through faster-whisper and CTranslate2 | MIT |
| Kokoro 82M voice | Apache 2.0 |
| phonemizer-fork and espeak-ng, which Kokoro uses to find how words are spoken | GPL 3.0 |
| sherpa-onnx and its wake word model | Apache 2.0 |
| CAM++ voice recognition from 3D-Speaker | Apache 2.0 |
| Qt for Python (PySide6), the windows | LGPL 3.0 |
| PyTorch | BSD style |
| OpenCV, colours and shapes on the screen | Apache 2.0 |
| pypdf, for PDF files | BSD |
| uv, used by the installer | Apache 2.0 or MIT |

If you pass on LUK together with these parts as one package, their terms apply to that package. This matters most for the GPL parts.

The installer `LUK-Setup.exe` contains LUK's code, Python (PSF licence), Qt for Python (LGPL 3.0) and httpx (BSD). It is built by
`.github/workflows/release.yml` from this repository, so you can rebuild it with another version of Qt.
