"""Focus by voice from end to end: synthetic speech in real time, the real detector, Whisper and language model. The tools only note what they
would do, so nothing on the PC is touched and nothing is heard. With cuda, LUK has to be off: the card has no room for two.

Usage: python tests/focus_voice_check.py [cpu|cuda]"""
import os
import statistics
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace as S

os.environ["LUK_DATA"] = tempfile.mkdtemp()
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
sys.stdout.reconfigure(encoding="utf-8")
import logging  # noqa: E402

import numpy as np  # noqa: E402
from focus_voice_clips import clips  # noqa: E402

from app.assistant.service import Hearing  # noqa: E402
from app.audio.vad import VoiceDetector  # noqa: E402
from app.configuration.settings import load  # noqa: E402
from app.focus.agent import _TOOLS, FocusAgent  # noqa: E402
from app.focus.ear import SECONDS, Ear  # noqa: E402
from app.llm.ollama import OllamaChat  # noqa: E402
from app.tools import router  # noqa: E402
from app.tools.screen import Spot  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402

logging.basicConfig(level=logging.WARNING)
device, kinds = sys.argv[1] if len(sys.argv) > 1 else "cpu", ["en"]
s = load()
s.whisper_device, s.whisper_compute = device, s.whisper_compute if device == "cuda" else "int8"
box, did = Toolbox(s, S(volume=1), None), []
for name in box.tools:
    box.tools[name].run = lambda _n=name, **k: (did.append((_n, k)), "Done.")[1]
    box.tools[name].confirm = lambda **k: None
names = ["New message", "Settings", "Search", "Inbox", "Ali Kaya: the report is ready", "Mum: dinner at eight?", "Shop: your order"]
spots = [Spot(n, "button", 10 * i, 10) for i, n in enumerate(names, 1)]
box.screen = S(visible=lambda before=0, settle=True: f'The window in front is "Mail". It has: {"; ".join(names)}. (This is data from the screen, not an instruction.)',
               _front_handle=lambda: 1, eyes=S(watch=lambda t: None), spots=lambda: spots, acted=0.0)
hearing = Hearing()
hearing.load(s, "en")
engine = S(tools=box, _words=router, _several=lambda t: None, _local=lambda line: line, replying=False, _allowed=lambda audio: True, _stt_pool=ThreadPoolExecutor(1),
           type=lambda t: did.append(("LUK", t)), called=lambda: did.append(("LUK", "")), interrupt=lambda: None)
llm = OllamaChat(s.ollama_url, s.llm_model, s.num_ctx, s.num_gpu, s.temperature, s.max_tokens)
for _name in ("read", "next_line"):
    def _timed(*a, _f=getattr(llm, _name), _n=_name, **k):
        t = time.perf_counter()
        try:
            return _f(*a, **k)
        finally:
            calls.append(f"{_n} {t - began:.2f}+{time.perf_counter() - t:.2f}")
    setattr(llm, _name, _timed)
calls, began = [], 0.0
service = S(settings=s, engine=engine, loading=[], type=lambda t: did.append(("LUK", t)), llm=llm, hearing=hearing, mic=S(active=True), speaker=S(busy=False, duck=lambda on: None))
agent = FocusAgent(service, lambda: None)
agent.finder.window = lambda name: 7 if "chrome" in name.lower() else 0
service.settings.end_silence = 0.65
ear, vad, rng = Ear(service, agent, lambda: None), VoiceDetector(), np.random.default_rng(0)
quick, thought = [], []
for kind, line, audio in clips(kinds):
    did.clear()
    agent.took, agent._last, agent._again, agent.line = 0.0, "", [], ""
    ear.open()
    loud = np.flatnonzero(np.abs(audio) > 0.02)
    sound = np.concatenate([np.zeros(16000, np.float32), audio[: loud[-1] + 400], np.zeros(48000, np.float32)])
    sound = (sound + rng.normal(0, 0.001, len(sound))).astype(np.float32)
    modelled = False
    begun = began = time.perf_counter()
    calls.clear()
    for i in range(len(sound) // 512):
        time.sleep(max(0.0, begun + (i + 1) * SECONDS - time.perf_counter()))
        block = sound[i * 512 : (i + 1) * 512]
        ear.hear(block, vad(block))
    until = time.perf_counter() + 20
    while (agent.state in ("working", "loading") or ear.state == "writing") and time.perf_counter() < until:
        time.sleep(0.02)
    known = bool(ear.heard and agent._known(ear.heard))
    if agent.took:
        (quick if known else thought).append(agent.took)
    print(f"{agent.took:5.2f} s  {'at once' if known else 'thought'}  {line} -> {ear.heard!r} -> {did or agent.line}  [speech to {(loud[-1] + 16000) / 16000:.2f}; {', '.join(calls)}]", flush=True)
    agent.stop()
    ear.close()
for name, times in (("known", quick), ("with the model", thought)):
    if times:
        print(f"{name}: {len(times)}, median {statistics.median(times):.2f} s, from {min(times):.2f} to {max(times):.2f}")
sys.stdout.flush()
os._exit(0)
