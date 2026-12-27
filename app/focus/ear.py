"""The ear of Focus. While it is open, everything the user says is meant to be done at once, and Focus answers by doing it.

It uses LUK's microphone and LUK's speech recognition. A sentence is written down as soon as the user pauses. If it is a command that
is complete as it stands, it runs right then, and otherwise after a moment more of silence, or when the shortcut is let go.
"""
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

import numpy as np

from app.audio.vad import BLOCK
from app.focus.spoken import after_name, meant
from app.wakeword.phrases import after_wake_word

log = logging.getLogger("luk")
SECONDS = BLOCK / 16000
PRE_ROLL = 12  # blocks kept from before speech was noticed
EARLY = 0.19  # seconds of silence after which the words are written down
END = 0.6  # seconds of silence that end a sentence which may go on
LONGEST = int(40 / SECONDS)
STAYS, CALLED = 120.0, 25.0  # seconds without a word until it closes: opened with the shortcut, or called by name


class Ear:
    def __init__(self, service, agent, tell: Callable[[], None]):
        """tell() says that something here has changed. It is called on any thread."""
        self._service, self._agent, self._tell = service, agent, tell
        self.on = False
        self.state = "off"  # "listening", "hearing" the user, or "writing" it down
        self.heard = ""  # the last sentence
        self.note = ""  # why nothing was done with it
        self.held = False  # the shortcut is held down, and letting it go ends the sentence
        self.begun = 0.0
        self._lock = threading.RLock()
        self._voices = ThreadPoolExecutor(1, "focus voice")
        self._work = ThreadPoolExecutor(1, "focus words")
        self._stays, self._until, self._stranger_at, self._round = STAYS, 0.0, -1e9, 0
        self._named = False  # opened by its name, which the writing still has to confirm
        self._letting_go = False
        self._clear()

    def _clear(self) -> None:
        self._recent: deque[np.ndarray] = deque(maxlen=PRE_ROLL)
        self._speech: list[np.ndarray] = []
        self._voiced = self._silent = 0.0
        self._early: tuple[Future, Future] | None = None
        self._ended = 0.0  # time.perf_counter() at the last sound of the voice
        self._window = 0  # the window in front at that moment: the one that the user means

    @property
    def speaking(self) -> bool:
        return bool(self._speech)

    def _become(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self._tell()

    # Opening and closing

    def open(self, seed: list[np.ndarray] = (), named: bool = False) -> bool:
        """seed is what the user has said already, if they called Focus by its name. False if there is no microphone."""
        service = self._service
        if not service.engine or not service.mic or not service.mic.active:
            return False
        engine = service.engine
        if engine.replying or service.speaker.busy:
            engine.interrupt()
        with self._lock:
            self._clear()
            self._speech, self._named = list(seed), named
            self._ended = time.perf_counter()
            self._stays = CALLED if named else STAYS
            self._until, self.begun = time.monotonic() + self._stays, time.monotonic()
            self.heard = self.note = ""
            self.held = self._letting_go = False
            self._round += 1
            self.state, self.on = "hearing" if seed else "listening", True
        if service.llm:
            service.llm.give_way()
        self._agent.prepare()
        self._tell()
        return True

    def close(self) -> None:
        with self._lock:
            if not self.on:
                return
            self.on, self.held = False, False
            self._round += 1
            self._clear()
            self.state = "off"
        self._service.speaker.duck(False)
        self._tell()

    def hold(self) -> None:
        """The shortcut is still down, so pauses do not end the sentence."""
        if self.on:
            self.held = True
            self._tell()

    def let_go(self) -> None:
        """What was said until now is all."""
        self._letting_go = True

    # Hearing. LUK's loop calls this for every block while the ear is open

    def hear(self, block: np.ndarray, speech: float) -> None:
        with self._lock:
            if self.on:
                self._hear(block, speech)

    def _hear(self, block: np.ndarray, chance: float) -> None:
        threshold = self._service.settings.vad_threshold
        if not self._speech:
            self._recent.append(block)
            self._voiced = self._voiced + SECONDS if chance >= threshold else max(0.0, self._voiced - SECONDS)
            if self._voiced >= 0.09:
                self._speech, self._silent, self._early = list(self._recent), 0.0, None
                self._ended = time.perf_counter()
                self._service.speaker.duck(True)
                self._become("hearing")
                self._agent.prepare()  # the model reads the screen of now while the user speaks
            elif self._letting_go:
                self.close()  # held and let go without a word
            elif time.monotonic() > self._until and self._agent.state not in ("loading", "working", "asking"):
                self.close()
            return
        self._speech.append(block)
        if chance >= threshold - 0.15 and len(self._speech) < LONGEST:
            self._silent, self._early, self._ended, self._window = 0.0, None, time.perf_counter(), self._agent.in_front()
            if not self._letting_go:
                return
        else:
            self._silent += SECONDS
        if not self._early and (self._letting_go or self._silent >= EARLY):
            self._early = self._write(np.concatenate(self._speech))
        if not self._early:
            return
        writing = self._early[0]
        if self._letting_go or not self.held and (self._silent >= END or writing.done() and not writing.exception() and writing.result()[2]):
            self._finish()

    def _write(self, audio: np.ndarray) -> tuple[Future, Future]:
        """The words and whose voice it is, both at the same time."""
        engine = self._service.engine
        allowed = self._voices.submit(lambda: self.held or engine._allowed(audio))  # whoever holds the key down sits at the PC
        return engine._stt_pool.submit(self._words, audio), allowed

    def _words(self, audio: np.ndarray) -> tuple[str, str, bool]:
        """(what was said, another reading of it if that is not clear, whether it is a complete command)"""
        begun = time.perf_counter()
        text, other = self._service.hearing.both(audio, self._complete)
        log.info("focus: written in %.2f s", time.perf_counter() - begun)
        return text, other, self._complete(text)

    def _complete(self, text: str) -> bool:
        rest = after_name(text)
        said = text if rest is None else rest
        return bool(meant(said)) or self._agent.complete(said)

    def _finish(self) -> None:
        jobs, ended, last, window = self._early, self._ended, self._letting_go, self._window
        self._clear()
        self._letting_go = self.held = False
        self._until = time.monotonic() + self._stays
        self._service.speaker.duck(False)
        self._become("writing")
        self._work.submit(self._act, jobs, ended, last, self._round, window)

    def _act(self, jobs: tuple[Future, Future], ended: float, last: bool, round_: int, window: int = 0) -> None:
        try:
            self._do(*jobs, ended, last, round_, window)
        except Exception:
            log.exception("focus could not follow")
            self.note = self._agent._local("Something went wrong with that, sir.")
        finally:
            with self._lock:
                if self.on and round_ == self._round:
                    self._become("hearing" if self._speech else "listening")
            self._tell()
            if last and round_ == self._round:
                self.close()  # one sentence for one press

    def _do(self, writing: Future, voice: Future, ended: float, last: bool, round_: int, window: int = 0) -> None:
        text, other, _ = writing.result()
        written = time.perf_counter()
        self.note = ""
        if not self.on or round_ != self._round:
            return
        rest, named = after_name(text), self._named
        if named:
            self._named = False
            if rest is None:
                log.info("focus: nobody called it")
                self.close()
                return
        if rest is not None:
            text, other = rest, after_name(other) or ""
        if not any(c.isalnum() for c in text):
            return  # a cough, or the name alone
        if not voice.result():
            if named:
                self.close()
            elif time.monotonic() - self._stranger_at > 20:
                self._stranger_at = time.monotonic()
                self.note = self._agent._local("That did not sound like you, so I left it.")
            return
        if (for_luk := after_wake_word(text)) is not None:
            self.close()
            self._service.engine.type(for_luk) if for_luk else self._service.engine.called()
            return
        self.heard = text
        self._tell()
        if meant(text) == "end" or meant(other) == "end":
            self._agent.stop()
            self.close()
            return
        self._agent.hear(text, other, ended, window)
        log.info("focus: heard %.2f s after the end of the speech", written - ended)
