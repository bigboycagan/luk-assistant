# What LUK uses from others

LUK's own code is under the MIT licence (see `LICENSE`). None of the models and libraries below is in this repository, except one small
settings file of Pocket TTS, `app/speech/peter.yaml`, whose licence is at the end. Setup downloads
them from their makers, and each stays under its own licence.

| Part | Licence |
| --- | --- |
| Qwen 3.5 9B, through Ollama | Apache 2.0, Ollama MIT |
| Qwen4 35B A3B, GGUF by ISTA-DASLab (Mark, optional) | Apache 2.0 |
| llama.cpp (Mark, optional) | MIT, with NVIDIA's CUDA runtime files under NVIDIA's terms |
| Whisper, through faster-whisper and CTranslate2 | MIT |
| Pocket TTS by Kyutai, LUK's voice | code MIT, [weights](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning) [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), used unchanged |
| "Peter Yearsley", the speaker of that voice, from [Kyutai TTS voices](https://huggingface.co/kyutai/tts-voices) (voice-zero) | CC0. The speaker does not endorse LUK |
| Kokoro 82M, the classic voice | Apache 2.0 |
| num2words, numbers in words | LGPL 2.1 |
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

Kyutai forbids using Pocket TTS to imitate a person without their consent, to deceive, or for anything unlawful. That applies to you too.

## Licence of `app/speech/peter.yaml`, from Pocket TTS by Kyutai

Permission is hereby granted, free of charge, to any
person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the
Software without restriction, including without
limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of
the Software, and to permit persons to whom the Software
is furnished to do so, subject to the following
conditions:

The above copyright notice and this permission notice
shall be included in all copies or substantial portions
of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF
ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A
PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT
SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION
OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR
IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
