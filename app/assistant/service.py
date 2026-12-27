"""LUK without a window: starts the parts in the order that matters, and keeps them alive.

First the ears (sound, wake word, claps) and the commands, which take about two seconds. Qwen, Whisper and the voice load
meanwhile. A request that comes earlier waits for the part it needs, and LUK says so.
"""
import gc
import logging
import threading
import time
from collections.abc import Callable

from app.configuration.settings import Settings, load, save
from app.focus.agent import FocusAgent
from app.focus.ear import Ear

log = logging.getLogger("luk")


class Hearing:
    """Speech recognition that may still be loading. A request waits until it is there."""

    def __init__(self):
        self._there, self._model, self._error = threading.Event(), None, None

    @property
    def ready(self) -> bool:
        return self._there.is_set()

    def load(self, settings: Settings, lang: str) -> None:
        self._there.clear()
        self._model = None
        gc.collect()  # frees the GPU memory of the previous model
        try:
            from app.speech.stt import SpeechRecognizer

            name = settings.whisper_model
            self._model, self._error = SpeechRecognizer(name, lang, settings.whisper_device, settings.whisper_compute), None
            self._model.names = lambda: list(settings.favourites)
        except Exception as error:
            self._error = error
            raise
        finally:
            self._there.set()

    def transcribe(self, audio, lang: str | None = None) -> str:
        self._there.wait()
        if self._error:
            raise self._error
        return self._model.transcribe(audio, lang)

    def both(self, audio, complete) -> tuple[str, str]:
        self._there.wait()
        if self._error:
            raise self._error
        return self._model.readings(audio, complete)


class Service:
    def __init__(self, send: Callable[[str, object], None]):
        self._send, self.settings = send, load()
        self.engine = self.mic = self.speaker = self.llm = self.voice = self.desk = None
        self.hearing = Hearing()
        self.focus = FocusAgent(self, lambda: self._send("focus", None))
        self.ear = Ear(self, self.focus, lambda: self._send("focus", None))
        self.listening = True  # what the user wants. The microphone can still be missing
        self.mic_problem = ""
        self._connected: tuple = ()
        self.loading: list[str] = ["ears", "hearing", "voice", "mind"]
        self._mind, self._closing = threading.Event(), threading.Event()
        self._audio = threading.Lock()  # one repair of the sound at a time
        self._start = time.perf_counter()

    # Start

    def start(self) -> None:
        for work in (self._load_core, self._load_mind):
            threading.Thread(target=self._guard, args=(work,), name=work.__name__, daemon=True).start()

    def _guard(self, work: Callable[[], None]) -> None:
        try:
            work()
        except Exception as error:
            log.exception("start failed")
            if not self._closing.is_set():
                self._send("error", str(error))

    def _loaded(self, part: str) -> None:
        self.loading.remove(part)
        log.info("ready after %.1f s: %s", time.perf_counter() - self._start, part)
        self._send("loading", list(self.loading))

    def _ready(self, part: str) -> bool:
        return part not in self.loading

    def _load_mind(self) -> None:
        """Qwen lives in Ollama, a program of its own, so it can load beside everything else."""
        from app.llm.ollama import OllamaChat

        s = self.settings
        if s.llm_address:
            from app.llm.api import ApiChat

            self.llm = ApiChat(s.llm_address, s.llm_model, s.temperature, s.max_tokens)
        else:
            self.llm = OllamaChat(s.ollama_url, s.llm_model, s.num_ctx, s.num_gpu, s.temperature, s.max_tokens)
        self._mind.set()
        from app.assistant.persona import system_prompt

        self.llm.warm_up(system_prompt("en"))
        self._loaded("mind")

    def _load_core(self) -> None:
        from app.assistant.engine import Engine
        from app.audio.devices import AudioError, EchoCanceller, Microphone, Speaker, connected
        from app.speech.voice import Voice
        from app.tools.toolbox import Toolbox
        from app.wakeword.spotter import WakeWord

        gc.disable()  # thousands of modules are loaded now, and looking for garbage among them only costs time
        s = self.settings
        canceller = EchoCanceller()
        self.speaker = Speaker(canceller, s.output_device, s.volume)
        self.mic = Microphone(canceller, s.input_device, self.speaker.latency)
        self.voice = Voice(s)
        self._mind.wait()
        self.engine = Engine(s, self.mic, self.speaker, self.hearing, self.llm, self.voice, Toolbox(s, self.speaker, self.llm), WakeWord(), self._send, self._ready)
        self.engine.ear = self.ear
        self.engine.tools.screen.pointed = lambda x, y: self._send("pointed", (x, y))
        self.engine.tools.screen.mark = lambda what: self._send("mark", what)
        self._set_desk()
        if self._closing.is_set():
            return
        try:
            self._connected = connected()
            self.mic.start()
        except AudioError as error:
            self._mic_failed(error)
        self.engine.start()
        self._loaded("ears")
        # The two share Python's lock while importing, so one after the other is as fast as both at once
        self.hearing.load(s, self.engine.lang)
        self._loaded("hearing")
        self.voice.load(self.engine.lang)
        self._loaded("voice")
        gc.enable()
        gc.collect()
        gc.freeze()
        self._check_sound()
        self.voice.prepare_lines(self.engine.lang, lambda: self.engine.replying or self.engine.awake)

    def _set_desk(self) -> None:
        """The place of the large model."""
        from app.coworker.desk import Desk

        tools = self.engine.tools
        self.desk = tools.desk = Desk(self.settings, self.llm, lambda: self._send("coworker", None), lambda line: tools.announce(lambda: line))
        focus, asked = self.focus, self.llm.called
        self.desk.make_room = lambda: focus.leave(back=False)
        self.llm.called = lambda: focus.leave() if focus.holds else asked()

    def _check_sound(self) -> None:
        """Say so if LUK cannot be heard, or cannot hear."""
        from app.tools.system import is_silent

        if is_silent():
            self._send("notice", "muted")
        if self.mic.active and self.mic.loudest < 1e-4:  # -80 dBFS: even a quiet room is louder
            self._send("notice", "silent_mic")

    # Sound devices

    def _mic_failed(self, error: Exception) -> None:
        if str(error) != self.mic_problem:
            log.warning("microphone: %s", error)
        self.mic_problem = str(error)
        self._send("mic", self.mic_problem)

    def set_listening(self, on: bool) -> None:
        """Off closes the microphone, so nothing listens and Windows shows it as free."""
        self.listening = on
        threading.Thread(target=self._repair, name="sound", daemon=True).start()

    def devices_changed(self) -> None:
        """Windows says that a sound device came or went. PortAudio has to look again."""
        if self.engine:
            threading.Thread(target=self._compare, name="sound", daemon=True).start()

    def _compare(self) -> None:
        """The message comes for any USB device, and some drivers also send one when LUK opens the microphone. Start the
        sound again only if there is something new, or LUK would do so without end."""
        from app.audio import devices

        now = devices.connected()
        if now != self._connected or self.mic_problem or self.mic.lost:
            self._connected = now
            log.info("the sound devices have changed")
            self._repair(True)

    def check_devices(self) -> None:
        """A stream can also stop without a word from Windows."""
        if self.mic and (self.mic.lost or self.speaker.lost):
            log.warning("a sound device has stopped answering")
            threading.Thread(target=self._repair, args=(True,), name="sound", daemon=True).start()

    def _repair(self, look_again: bool = False) -> None:
        from app.audio import devices

        if not self.mic or self._closing.is_set():
            return
        with self._audio:
            if look_again:
                wait = time.monotonic() + 60
                while self.speaker.busy and not self.speaker.lost and time.monotonic() < wait:
                    time.sleep(0.2)  # let LUK finish the sentence
                self.mic.stop()
                self.speaker.close()
                devices.refresh()
            try:
                self.mic.start() if self.listening else self.mic.stop()
                self.mic_problem = ""
                self._send("mic", "")
            except devices.AudioError as error:
                self._mic_failed(error)

    # Requests from the interface

    def type(self, text: str) -> None:
        if self.engine:
            self.engine.type(text)

    def interrupt(self) -> None:
        if self.engine:
            self.engine.interrupt()
            self.engine.tools.music.stop()

    def answer(self, yes: bool) -> None:
        if self.engine:
            self.engine.answer(yes)

    def change(self, name: str, value) -> None:
        """Apply a setting now, and keep it for the next start."""
        save({name: value})
        setattr(self.settings, name, value)
        if name == "greeting_song" and self.engine:
            self.engine.tools.music.song = value

    def set_voice(self, name: str) -> None:
        """Another voice for English."""
        if not self.engine or name == self.settings.english_voice or self.loading:
            return
        if self.engine.lang != "en":
            return self.change("english_voice", name)
        self.engine.interrupt()
        threading.Thread(target=self._guard, args=(lambda: self._revoice(name),), name="voice", daemon=True).start()

    def _revoice(self, name: str) -> None:
        self._start = time.perf_counter()
        self.loading.append("voice")
        self._send("loading", list(self.loading))
        before = self.settings.english_voice
        self.change("english_voice", name)
        try:
            self.voice.renew()
        except Exception:
            self.change("english_voice", before)
            self.voice.renew()
            raise
        finally:
            self._loaded("voice")
        self.voice.prepare_lines("en", lambda: self.engine.replying or self.engine.awake)

    @property
    def memory(self):
        return self.engine.tools.memory if self.engine else None

    def levels(self) -> tuple[float, float]:
        return (self.mic.level if self.mic else 0.0, self.speaker.level if self.speaker else 0.0)

    def close(self, keep_mind: bool = False) -> None:
        """Stop listening first, then everything else. keep_mind leaves Qwen loaded for a restart."""
        self._closing.set()
        self.ear.close()
        self.focus.close()
        if self.desk:
            self.desk.close()
        if self.mic:
            self.mic.stop()
        if self.engine:
            self.engine.stop()
        if self.speaker:
            self.speaker.close()
        if self.llm and not keep_mind:
            self.llm.release()
        log.info("LUK is off")
