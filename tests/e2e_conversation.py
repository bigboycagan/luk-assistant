"""Conversations through the real service and the real models, with synthetic speech as the microphone.

Usage: python tests/e2e_conversation.py
Nothing is played aloud, and commands that would open or change something are only recorded. LUK itself has to be closed.
"""
import logging
import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-e2e-")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).parents[1]))
from app.audio import devices  # noqa: E402
from app.audio.vad import BLOCK  # noqa: E402

REALLY = {"get_time", "get_gpu_stats", "get_system_stats", "remember", "recall", "recall_talks", "forget", "set_reminder", "list_reminders", "cancel_reminder",
          "add_task", "list_tasks", "finish_task", "set_language", "go_offline", "briefing"}


class FakeMic:
    """Delivers silence, or whatever say() was given, at real-time speed."""

    active, lost, level, loudest, name = True, False, 0.0, 0.01, "test"

    def start(self): ...
    def stop(self): ...

    def __init__(self, *_):
        self.blocks, self.pending = queue.Queue(), queue.Queue()
        threading.Thread(target=self._run, daemon=True).start()

    def say(self, audio):
        for i in range(0, len(audio) - BLOCK, BLOCK):
            self.pending.put(audio[i : i + BLOCK])

    def _run(self):
        rng, due = np.random.default_rng(0), time.perf_counter()
        while True:
            due += BLOCK / 16000
            time.sleep(max(0, due - time.perf_counter()))
            block = self.pending.get() if not self.pending.empty() else np.zeros(BLOCK, np.float32)
            block = (block + rng.normal(0, 0.001, BLOCK)).astype(np.float32)
            self.blocks.put((block, [block]))


class FakeSpeaker:
    """Keeps time like a real speaker, silently."""

    music_ahead, latency, lost, level = 0, 0.0, False, 0.0

    def __init__(self, *_):
        self.stop()

    def close(self):
        pass

    def duck(self, on):
        pass

    def stop_music(self):
        pass

    def play(self, audio, rate):
        now = time.perf_counter()
        if not self.busy:
            self._start, self._base = now, self.queued
        self.queued += int(len(audio) * 48000 / rate)
        return self.queued

    @property
    def played(self):
        return min(self.queued, int(self._base + (time.perf_counter() - self._start) * 48000)) if self.queued else 0

    @property
    def busy(self):
        return self.played < self.queued

    def stop(self):
        self.queued, self._base, self._start = 0, 0, time.perf_counter()


def clips(lines: list[str]) -> dict[str, np.ndarray]:
    """The user's side, in voices other than LUK's, at 16 kHz."""
    from app.speech.tts import KokoroVoice

    out = {}
    engine = KokoroVoice("bm_george", 1.0, 1.0, "cpu")
    for text in lines:
        audio = engine.synthesize(text)
        out[text] = np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio).astype(np.float32)
    return out


ENGLISH = ["Hey Luke, how are you?", "Why is Linux gaming different from Windows?", "Can you explain that more simply?", "Remember that I am building a space game in Roblox.",
           "What do you know about me?", "Open Chrome.", "What is my graphics card temperature?", "Go offline."]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="      %(message)s")
    for noisy in ("httpx", "faster_whisper", "huggingface_hub", "phonemizer", "comtypes"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    spoken = clips(ENGLISH)
    devices.Microphone, devices.Speaker = FakeMic, FakeSpeaker
    from app.assistant.service import Service

    state = {"now": "", "said": "", "control": ""}

    def on_event(kind, data):
        if kind == "state":
            state["now"] = data
        elif kind == "luk":
            state["said"] = data
        elif kind == "control":
            state["control"] = data
        elif kind in ("user", "error"):
            print(f"  {kind}: {data}")

    service = Service(on_event)
    service.settings.wake_word = service.settings.clap_activation = service.settings.welcome = False
    service.change = lambda name, value: setattr(service.settings, name, value)  # settings.json stays as it is
    service.start()

    def wait(test, seconds, what):
        limit = time.perf_counter() + seconds
        while not test():
            if time.perf_counter() > limit:
                raise TimeoutError(f"{what}, state is {state['now']}")
            time.sleep(0.005)

    wait(lambda: service.engine and not service.loading, 180, "loading")
    box = service.engine.tools
    real = box.call
    box.call = lambda name, args: (print(f"  tool: {name} {args}"), real(name, args) if name in REALLY else "Done.")[1]

    for text in ENGLISH:
        print(f"\n> {text}")
        state["said"] = ""
        service.mic.say(spoken[text])
        wait(lambda: state["now"] == "hearing", 20, "hearing")
        wait(lambda: state["said"] and state["now"] == "listening", 120, "an answer")
        print(f"  LUK: {state['said']}")
    print("\nleft with:", state["control"])
    os.system("nvidia-smi --query-gpu=memory.used --format=csv,noheader")
    service.close()
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
