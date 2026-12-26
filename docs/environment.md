# Environment and measurements (2026-12-26)

| Item | Found |
| --- | --- |
| Python | 3.12.10, project virtual environment in `.venv` |
| Ollama | 0.40.26 |
| Primary model | a Qwen 3.5 9B variant (Q4_K_M, 6.6 GB on disk) |
| NVIDIA driver | 621.47; PyTorch 2.14.1+cu126 sees the GPU |
| Computer | laptop, 8 GB graphics card, i7-13800H |

CPU turbo was off, so the CPU timings are slower than this processor can manage.

## Where each model runs

| Model | CPU | GPU | Choice |
| --- | --- | --- | --- |
| Kokoro, 2.9 s sentence | about 1,050 ms | about 150 ms | GPU |
| Whisper small.en | | about 0.2 s | GPU, int8_float16 |
| Qwen, all layers on GPU | | 29 tok/s | see below |

With every Qwen layer on the GPU, all models load, but Windows moves about 300 MB to system
memory. Whisper then took 6 s and Kokoro 1 to 3 s. With `num_gpu: 31`, Qwen drops to 24 tok/s, the
other two return to full speed, and about 1.4 GB stays free.

Use `127.0.0.1`, not `localhost`, for Ollama: switching removed about 2 s from every request.
`num_ctx` and `num_gpu` must be the same in every request, or Ollama reloads the model.

## Latency in simulated conversations

Measured from the end of the user's speech, with Whisper small.en:

| Request | LUK's first audio |
| --- | --- |
| Plain command ("Open Steam") | 0.8 to 1.2 s; 1.5 s in the full app |
| Conversation | 1.7 to 3.1 s |
| Command that Qwen has to interpret | 3 to 4 s |

0.65 s of each figure is the silence that ends the user's turn (`end_silence`).
small.en took 0.2 s where large-v3-turbo took 0.95 s, and got the test commands equally right.
Raising `num_gpu` from 31 to 33 gave no real gain and left only 0.3 GB of GPU memory free, so it stays at 31.
An interruption stops speech about 0.6 s after the user starts talking.

## Start and idle use

Before, LUK imported and loaded Whisper, Kokoro and Qwen one after another and only then opened the microphone. The log
of a real start shows 85 s, most of it Qwen loading from disk. Imports alone took about 10 s, since Kokoro pulls in torch,
transformers and spaCy. Now everything loads side by side and listening does not wait for it:

| Ready after | Cold | Files in the disk cache |
| --- | --- | --- |
| Wake word, claps, commands | 7.5 s | 2.8 s |
| Speech recognition | 12.8 s | 5.3 s |
| English voice | 63 s | 10 to 20 s |
| Qwen, already in GPU memory | 11 s | 1.6 s |

LUK's own short lines are kept as sound in `data/voice`, so a clap is answered before the voice model is there.

| Idle | Before | Now |
| --- | --- | --- |
| Processor, share of one core | 29% | 11% (16% with the panel open) |
| Memory | 2.4 GB | 2.3 GB, mostly PyTorch and CUDA |

The window drew 60 frames a second and the speaker stream never closed. Now a hidden panel draws nothing and the
speaker closes after 10 s of silence. What is left is the microphone: three streams, echo cancellation and the wake word.

## Is the graphics card used?

Yes. `tests/gpu_check.ps1` on 2026-12-26, with LUK open: Qwen 4.7 GB (31 of its layers, 79% of the model) and
LUK's Whisper and Kokoro 1.1 GB of GPU memory. Load is 8% when idle and 73 to 80% while Qwen writes, so it comes in
short bursts. During a reply the card ran at 25 W and 780 MHz, of 65 W and 3105 MHz, at 56 C, with the driver reporting
"SW Power Cap" and "SW Thermal Slowdown". Qwen wrote 21 to 22 tokens per second.

## Wake word and claps

- Wake word: the sherpa-onnx keyword model, on the CPU. It caught "Hey Luke", "Luke" and "hey luk" in 81 of 84
  synthetic clips. Alone it also fires on phrases such as "good luck", so the transcript has to contain the name
  before LUK reacts.
- Claps: synthetic claps pass at three spacings, and 204 s of synthetic speech caused no false alarm.

Windows filters the normal microphone stream: silence reads -110 dBFS there and -62 dBFS in raw mode, and the clap-like
sound above reached the laptop's raw stream at -23 dBFS but not its normal one. A wireless headset also weakened it
(-31 dBFS). LUK therefore takes speech from the normal stream and claps from the raw stream of every microphone.

## Voice

Median pitch of Kokoro's British male voices at normal settings: `bm_lewis` 100 Hz, `bm_fable` 128 Hz,
`bm_daniel` 129 Hz, `bm_george` 142 Hz. The default is an equal Lewis and George blend at pitch 0.92.

## Not tested yet

- Echo cancellation in the real room. The simulated room passed.
- Restart, shutdown, lock and flush DNS were not run for real. Their confirmation was tested with a harmless stand-in.

## Recognising the user's voice

`models/speaker/campplus.onnx` is 3D-Speaker's CAM++ (Chinese and English, 28 MB, Apache 2.0), run on the CPU by sherpa-onnx. Of four
models tried with 11 synthetic voices it separated short words best. `tests/voice_check.py` on 2026-12-26 with six synthetic speakers:
all 120 clips of other speakers refused, 23 of the owner's 24 accepted, and the miss was a single short word. A real voice in a real
room has not been measured. Each comparison is in `luk.log` as `voice: 0.83, needs 0.60`.
The limit is set from how alike the five taught sentences are, between 0.42 and 0.60, and 0.17 lower for less than 1.1 s of speech.

## Research

About 65 to 70 s per topic, measured twice while LUK was open. Wikipedia refused requests without a contact address (403), so it is off
until `research_contact` is set. Used without a key: DuckDuckGo's answer API, OpenAlex, Stack Exchange, and Hacker News search by Algolia.
