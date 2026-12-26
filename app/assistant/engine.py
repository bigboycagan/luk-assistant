"""The conversation loop: wake, hear, act or think, speak, and stop when interrupted."""
import ctypes
import difflib
import itertools
import logging
import queue
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor

import numpy as np

from app.assistant.persona import LANGUAGE_NOTE, TOOL_RULES, system_prompt
from app.assistant.manners import Manners, part_of_day
from app.assistant.watch import Watch, briefing, in_full_screen
from app.audio.clap import CLAP, ClapDetector
from app.audio.owner import Lesson, Owner
from app.audio.vad import BLOCK, VoiceDetector
from app.configuration.settings import Settings
from app.speech.sentences import SentenceSplitter
from app.tools import router
from app.wakeword.phrases import after_wake_word

log = logging.getLogger("luk")
BLOCK_SECONDS = BLOCK / 16000
PRE_ROLL = 12  # blocks kept from before speech was noticed
EARLY_STT = 0.32  # seconds of silence after which transcription starts early
WAKE_CONTEXT = int(2.0 / BLOCK_SECONDS)  # audio kept from before the wake word was spotted
LONGEST = int(30 / BLOCK_SECONDS)
_DISMISS = re.compile(r"(?:never ?mind|go to sleep|that(?:'s| is| will be) all|goodbye|bye|stop listening|stop|be quiet|quiet)[\s,]*(?:luke?|sir|thanks|thank you)?")
_OFFER = re.compile(r"(?:how (?:can|may) i (?:help|assist|be of).*|is there anything else.*|(?:would you like|do you need) (?:any )?(?:more|further|anything).*|let me know if.*)", re.I)
_AND = re.compile(r"\s*,?\s*\b(?:and then|then|and)\b\s*", re.I)
_SCREEN_WORK = {"click", "type_text", "press_key", "scroll"}


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _mouse() -> tuple[int, int]:
    point = _Point()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def _moved(before: tuple[int, int]) -> bool:
    """The user has taken the mouse since LUK last used it."""
    now = _mouse()
    return abs(now[0] - before[0]) + abs(now[1] - before[1]) > 40


class Turn:
    """One reply. Setting cancelled stops every stage of it."""

    def __init__(self):
        self.cancelled = threading.Event()
        self.rest = False  # sleep afterwards: music from a browser follows, and LUK would hear the singer
        self.times: dict[str, float] = {"heard_end": time.perf_counter()}


class Engine:
    """mic needs .blocks of (clean, raw) audio, speaker needs the methods of Speaker. Tests pass in fakes."""

    def __init__(self, settings: Settings, mic, speaker, stt, llm, tts, tools, wake, on_event: Callable[[str, object], None],
                 ready: Callable[[str], bool] = lambda part: True):
        """stt, llm and tts may still be loading: ready("hearing"), ready("mind") and ready("voice") tell. Using one waits for it."""
        self.settings, self.mic, self.speaker = settings, mic, speaker
        self.stt, self.llm, self.tts, self.tools, self._wake = stt, llm, tts, tools, wake
        self._emit = on_event
        self._ready, self._manners = ready, Manners()
        self._vad = VoiceDetector()
        self._claps: list[ClapDetector] = []  # one for each microphone
        self._stt_pool = ThreadPoolExecutor(1, "stt")
        self.owner = Owner()
        self._lesson: Lesson | None = None  # the user is teaching LUK their voice
        self._lesson_at = self._stranger_at = -1e9
        tools.teach_voice, tools.listen_to = self.teach_voice, self._listen_to
        if llm:
            llm.idle = lambda: not self.replying and not tools.busy and not in_full_screen()  # a game needs the graphics card more
        self._history: list[dict] = []
        self._turn: Turn | None = None
        self._news: deque[Callable[[], str]] = deque()  # what LUK wants to say by itself
        self.tools.announce = self._news.append
        self._watch = Watch(self._news.append, settings, self.welcome)
        self._last_talk = -1e9  # when LUK and the user last had to do with each other
        self._last_clap = -1e9
        self._deaf_to_claps = 0.0
        self._said = ""  # LUK's latest words, to recognise them in the microphone
        self._cut_in = False  # the user's next words interrupted LUK
        self._learning = threading.Lock()
        self._learn_at = 0.0
        self._awake_until = 0.0
        self._unfinished: tuple[str, str] | None = None  # a request that waits for a yes in the middle
        self._resting: bool | None = None  # what the interface was last told
        self._running = False
        self._thread: threading.Thread | None = None

    # Control

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._listen, name="listen", daemon=True)
        self._thread.start()
        self.tools.reminders.start()
        self._watch.start()

    def stop(self) -> None:
        self._running = False
        self.tools.reminders.stop()
        self._watch.stop()
        self.interrupt()
        self.tools.music.stop()
        self.tools.research.stopped.set()
        if self.tools.workshop.on:
            self.tools.workshop.stop()
        if self._thread:
            self._thread.join(2)
        self._stt_pool.shutdown(wait=False, cancel_futures=True)

    def interrupt(self) -> None:
        turn = self._turn
        if turn and not turn.cancelled.is_set():
            turn.cancelled.set()
            self.speaker.stop()

    @property
    def lang(self) -> str:
        return "en"

    def type(self, text: str) -> None:
        """A request that was typed in the window."""
        self.interrupt()
        self._emit("user", text)
        self._stay_awake()
        self._begin(lambda turn: self._respond(turn, text, self.lang))

    def welcome(self, away: float) -> None:
        """The user is back after so many seconds."""
        if not self.settings.welcome or away < self.settings.away_minutes * 60 or in_full_screen():
            return
        log.info("the user is back after %.0f minutes", away / 60)
        until = time.monotonic() + 60  # later it would be odd

        def line() -> str:
            if time.monotonic() > until or time.monotonic() - self._last_talk < 120:
                return ""
            due = self.tools.reminders.upcoming(1, hours=2)
            return " ".join([self._manners.say("welcome", self.lang), *([f"You have 1 reminder coming up: {due[0]}."] if due else [])])

        self._news.append(line)

    def answer(self, yes: bool) -> None:
        """The user pressed Yes or No in the window."""
        if self.tools.gate.pending:
            self.interrupt()
            self._begin(lambda turn: self._decide(turn, yes))

    @property
    def replying(self) -> bool:
        return self._turn is not None

    @property
    def awake(self) -> bool:
        return not self.settings.wake_word or time.monotonic() < self._awake_until

    def _stay_awake(self) -> None:
        seconds = self.settings.conversation_seconds
        if self.speaker.music_ahead:  # at full volume, singing would soon be taken for a request
            seconds = min(seconds, 8)
        self._awake_until = time.monotonic() + seconds

    def _show_rest(self, force: bool = False) -> None:
        resting = not self.awake
        if force or resting != self._resting:
            self._resting = resting
            self.speaker.duck(False)
            self._emit("state", "asleep" if resting else "listening")

    # Hearing

    def _clapped(self, unfiltered: list[np.ndarray]) -> bool:
        """Any microphone with a clear pair of claps will do. Unclear ones are left unanswered."""
        while len(self._claps) < len(unfiltered):
            self._claps.append(ClapDetector(self.settings.claps_needed))
        return CLAP in [clap(audio) for clap, audio in zip(self._claps, unfiltered)]

    def _listen(self) -> None:
        s = self.settings
        recent: deque[np.ndarray] = deque(maxlen=PRE_ROLL)
        speech: list[np.ndarray] = []
        voiced = silent = 0.0
        called = shown = False
        early: Future | None = None
        self._show_rest(force=True)
        while self._running:
            try:
                block, raw = self.mic.blocks.get(timeout=0.2)
            except queue.Empty:
                if not speech and not self.replying:
                    self._show_rest()
                    self._tell_news()
                    self._reflect()
                continue
            replying = self.replying
            if not replying and not voiced and not (speech and (called or self.awake)) and self._tell_news():
                speech = []
                continue

            # Claps and the wake word have their own small detectors, and never involve Whisper or Qwen
            if s.clap_activation and self._clapped(raw) and time.monotonic() > self._deaf_to_claps and not replying and not self.speaker.busy and not self.speaker.music_ahead:
                log.info("clap")
                speech, voiced = [], 0.0
                self._begin(self._answer_clap)
                continue
            prob = self._vad(block)
            if s.wake_word and self._wake(block, prob):
                called = True
                if not self.awake and not replying:
                    speech = speech[-WAKE_CONTEXT:]

            if not speech:
                recent.append(block)
                threshold = s.interrupt_threshold if replying else s.vad_threshold
                voiced = voiced + BLOCK_SECONDS if prob >= threshold else max(0.0, voiced - BLOCK_SECONDS)
                patience = s.interrupt_after * (2 if self.speaker.music_ahead else 1)
                if voiced >= (patience if replying else 0.09):
                    if replying:
                        log.info("interrupted by a voice")
                        self._cut_in = True
                        self.interrupt()
                        self._stay_awake()
                    speech, silent, early, shown = list(recent), 0.0, None, False
                elif not replying:
                    self._show_rest()
                    self._reflect()
                    if voiced == 0.0:
                        called = False
                continue

            speech.append(block)
            wanted = called or self.awake
            if wanted and not shown:
                shown = True
                self.speaker.duck(True)
                self._emit("state", "hearing")
            if not wanted:
                speech = speech[-LONGEST:]
            if prob >= s.vad_threshold - 0.15 and len(speech) < 2 * LONGEST:
                silent, early = 0.0, None
                continue
            silent += BLOCK_SECONDS
            if wanted and early is None and silent >= EARLY_STT:
                early = self._stt_pool.submit(self.stt.transcribe, np.concatenate(speech))
            if silent >= s.end_silence:
                if early:
                    transcript, was_awake, sound = early, self.awake, np.concatenate(speech)
                    self._emit("state", "thinking")
                    self._begin(lambda turn, t=transcript, a=was_awake, s=sound: self._understand(turn, t, a, s), silent)
                speech, voiced, early, called = [], 0.0, None, False
                recent.clear()
                self._vad.reset()

    def _tell_news(self) -> bool:
        """Say one thing that LUK wants to say by itself, if nothing else is going on."""
        if not self._news or self.speaker.busy or self.tools.gate.pending:
            return False
        self._begin(lambda turn, line=self._news.popleft(): self._announce(turn, line()))
        return True

    # Replying

    def _announce(self, turn: Turn, line: str) -> None:
        if not line:
            return
        self._emit("user", "")
        self._remember("assistant", self._tell(turn, [line]))
        self.tools.gate.extend()

    def _begin(self, work: Callable[[Turn], None], silent: float = 0.0) -> None:
        if self.llm:
            self.llm.give_way()
        turn = Turn()
        turn.times["heard_end"] -= silent
        self._turn = turn
        threading.Thread(target=self._run, args=(turn, work), name="reply", daemon=True).start()

    def _run(self, turn: Turn, work: Callable[[Turn], None]) -> None:
        try:
            work(turn)
        except Exception as error:  # the loop has to survive one failed reply
            log.exception("reply failed")
            self._emit("error", str(error))
        finally:
            if self._turn is turn:
                self._turn = None
                if turn.rest and not self.tools.gate.pending:
                    self._awake_until = 0.0
                self._emit("confirm", self.tools.gate.pending.question if self.tools.gate.pending else None)
                self._show_rest(force=True)
                self._last_talk = time.monotonic()
                self._learn_at = self._last_talk + self.settings.conversation_seconds + 15
                self._leave()

    def _leave(self) -> None:
        """Do what a tool left for after the reply: go offline or restart."""
        then, self.tools.then = self.tools.then, ""
        if then:
            self._emit("control", then)

    def _reflect(self) -> None:
        """In a quiet moment after a conversation, keep what is worth keeping. It stops as soon as the user speaks."""
        if not self.settings.learn or not self._learn_at or time.monotonic() < self._learn_at or self.tools.busy or not self._ready("mind"):
            return
        self._learn_at = 0.0
        if self.tools.memory.worth_reading and self._learning.acquire(blocking=False):
            threading.Thread(target=self._learn, name="learn", daemon=True).start()

    def _learn(self) -> None:
        try:
            self.tools.memory.learn(self.llm.reflect)
        except Exception:  # nothing is lost: the conversation stays on disk for the next time
            log.exception("could not read the last conversation")
        finally:
            self._learning.release()

    def _echo(self, text: str) -> bool:
        """True if an interruption was only LUK's own voice from the speakers."""
        cut_in, self._cut_in = self._cut_in, False
        heard, said = re.findall(r"\w+", text.lower()), re.findall(r"\w+", self._said.lower())
        if not cut_in or len(heard) < 3:
            return False
        same = sum(m.size for m in difflib.SequenceMatcher(None, heard, said, autojunk=False).get_matching_blocks())
        log.info("the interruption shares %d of %d words with LUK's own", same, len(heard))
        return same >= 0.75 * len(heard)

    def _understand(self, turn: Turn, transcript: Future, was_awake: bool, audio: np.ndarray) -> None:
        if not self._ready("hearing"):
            self._say(turn, [self._manners.say("loading", self.lang)])
        text = transcript.result()
        turn.times["transcribed"] = time.perf_counter()
        if turn.cancelled.is_set() or not any(c.isalnum() for c in text) or self._echo(text):
            return
        rest = after_wake_word(text)
        if rest is None and not was_awake:
            return  # the spotter was wrong: nobody called LUK
        if self._lesson and time.monotonic() - self._lesson_at < 90:
            self._emit("user", text)
            self._teach(turn, text if rest is None else rest, audio)
            return
        self._lesson = None
        if not _DISMISS.fullmatch((rest or text).lower().strip(" .!?")) and not self._allowed(audio):  # anyone may tell LUK to be quiet
            if rest is not None and time.monotonic() - self._stranger_at > 20:  # a voice in the background gets no answer
                self._stranger_at = time.monotonic()
                name = self.tools.memory.name
                self._tell(turn, ["I don't recognise that voice. " + (f"I take my instructions from {name}." if name else "I answer to one person only.")])
                turn.rest = not was_awake
            return
        self._stay_awake()
        self._emit("user", text)
        command = text if rest is None else rest
        if not command:
            self._say(turn, [self._manners.say("called", self.lang)])
            return
        self._respond(turn, command, self.lang)

    # Whose voice it is

    def _allowed(self, audio: np.ndarray) -> bool:
        if not self.settings.only_me or not self.owner.known:
            return True
        try:
            return self.owner.is_speaking(audio)
        except Exception:  # a missing model must not lock the user out
            log.exception("could not compare the voice")
            return True

    def teach_voice(self) -> str:
        """Begin the lesson. Returns what LUK says first."""
        self._lesson, self._lesson_at = Lesson(self.owner, self.lang), time.monotonic()
        return f"I'll learn your voice, sir. Please repeat five sentences after me, alone and in your usual tone.\n{self._lesson.sentence}"

    def start_lesson(self) -> None:
        """From the settings page."""
        self.interrupt()
        self._emit("user", "")
        self._stay_awake()
        self._begin(lambda turn: self._tell(turn, [self.teach_voice()]))

    def _teach(self, turn: Turn, text: str, audio: np.ndarray) -> None:
        lesson = self._lesson
        if _DISMISS.fullmatch(text.lower().strip(" .!?")) or re.fullmatch(r"(?:cancel).*", text.strip(), re.I):
            self._lesson = None
            self._tell(turn, ["Very well. I've stopped the lesson."])
            return
        result = lesson.hear(text, audio)
        if result in ("done", "failed"):
            self._lesson = None
        self._tell(turn, [{"next": f"Good. The next one:\n{lesson.sentence}" if result == "next" else "", "again": f"Once more, please:\n{lesson.sentence}" if result == "again" else "",
                           "done": "I know your voice now, sir. From here on I take orders from you alone.",
                           "failed": "That didn't work, sir. The samples were too different. Try again in a quiet moment."}[result]])
        self._lesson_at = time.monotonic()
        if result == "done":
            self._set("only_me", True)

    def _listen_to(self, who: str) -> str:
        if who == "me" and not self.owner.known:
            return self.teach_voice()
        self._set("only_me", who == "me")
        return "From here on I take orders from you alone." if who == "me" else "Very well. I'll listen to everyone."

    def _set(self, name: str, value) -> None:
        setattr(self.settings, name, value)
        self._emit("setting", (name, value))

    def _respond(self, turn: Turn, text: str, lang: str) -> None:
        if self.tools.gate.pending:
            answer = self.tools.gate.read(text)
            if answer is not None:
                self._remember("user", text)
                self._decide(turn, answer)
                return
            self.tools.gate.take()  # the user moved on, so the question no longer stands
            self._unfinished = None
        if _DISMISS.fullmatch(text.lower().strip(" .!?")):
            self.tools.music.stop()
            self._awake_until = 0.0
            return
        self._remember("user", text)
        if found := router.route(text, self.tools):
            self._act(turn, [found])
            return
        if several := self._several(text):
            self._act(turn, several)
            return
        if refusal := router.beyond_reach(text):
            self._remember("assistant", self._tell(turn, [refusal]))
            return
        if self.tools.busy:  # Qwen can do one thing at a time
            self._tell(turn, ["I'm still writing that program, sir. Plain commands work in the meantime."])
            return
        if not self._ready("mind"):
            self._say(turn, [self._manners.say("loading", self.lang)])
            self._emit("state", "thinking")
        self.tools.memory.heard("user", text)
        if router.looks_like_action(text):
            self._work(turn, text, lang)
            return
        stream = self.llm.stream(self._messages(text, lang))
        try:
            sentences = self._sentences(self._timed(turn, stream))
            first = next(sentences, "")
            if not router.claims_action(first):
                answer = self._say(turn, itertools.chain([first], sentences), lang)
                self._remember("assistant", answer)
                self.tools.memory.heard("assistant", answer)
                return
        finally:
            stream.close()
        self._work(turn, text, lang)  # Qwen says that it acts, so this was a request after all

    def _several(self, text: str) -> list[tuple[str, dict]] | None:
        """'Open Steam and then the calculator' as plain commands, if each part is one and none depends on what the last brought up."""
        parts = [p for p in _AND.split(text.strip(" .!?")) if p]
        if not 2 <= len(parts) <= 4:
            return None
        verb = re.match(r"(?:open|launch|start|close)\b", parts[0], re.I)
        found = [router.route(p, self.tools) or (router.route(f"{verb[0]} {p}", self.tools) if verb else None) for p in parts]
        return found if all(f and f[0] not in _SCREEN_WORK | {"look_at_screen", "check_this"} for f in found) else None

    def _work(self, turn: Turn, text: str, lang: str) -> None:
        """Let Qwen use tools step by step. After a step that shows something new, it sees the result and goes on."""
        schemas, done, asked = self.tools.schemas(text), [], False
        several = bool(re.search(r"\b(and|then|after that|also)\b", text, re.I))
        mouse = None
        for _ in range(self.settings.max_steps):
            messages = self._messages(text, lang, TOOL_RULES) if self._history[-1]["role"] == "user" else \
                [{"role": "system", "content": self._character + TOOL_RULES}, *self._history]  # after a step, its result comes last
            calls, words = self.llm.choose_tool(messages, schemas)
            turn.times.setdefault("first_token", time.perf_counter())
            if turn.cancelled.is_set():
                return
            new = [c for c in calls[:4] if c not in done]
            if not new:
                if not done and router.claims_action(words) and not asked:  # it described an action instead of calling a tool
                    log.info("the model claimed an action without a tool, asking again")
                    asked = True
                    self._history = self._history[-1:]
                    continue
                if not done:
                    if router.claims_action(words):
                        words = "I'm afraid I couldn't do that, sir. Nothing has been changed."
                    answer = self._tell(turn, self._sentences([words]))
                    self._remember("assistant", answer)
                    self.tools.memory.heard("assistant", answer)
                return
            if mouse and new[0][0] in _SCREEN_WORK and _moved(mouse):
                self._say(turn, [self._manners.say("stopped", self.lang)])
                return
            done += new
            self._act(turn, new)
            mouse = _mouse() if new[-1][0] in _SCREEN_WORK else None
            last = self.tools.tools.get(new[-1][0])
            if turn.cancelled.is_set() or self.tools.gate.pending or not last or not last.step or not (several or last.name == "look_at_screen"):
                if self.tools.gate.pending and several:
                    self._unfinished = text, lang
                return
        self._tell(turn, ["I've stopped there, sir. That was a good number of steps."])

    def _act(self, turn: Turn, calls: list[tuple[str, dict]]) -> None:
        used, lines = [], []
        for name, arguments in calls:
            tool = self.tools.tools.get(name)
            if tool and tool.notice:
                self._tell(turn, [tool.notice])
                self._emit("state", "thinking")
            if turn.cancelled.is_set():
                break
            used.append((name, arguments))
            lines.append(self.tools.call(name, arguments))
            if self.tools.gate.pending:
                break  # wait for the answer before doing anything else
            if tool and tool.quiet and arguments.get("action") != "pause":
                turn.rest = True
        turn.times["done"] = time.perf_counter()
        if not used:
            return
        # Recorded as real tool calls, so the model learns that an action needs a tool and not a sentence
        self._history.append({"role": "assistant", "content": "",
                              "tool_calls": [{"function": {"name": name, "arguments": args}} for name, args in used]})
        self._history += [{"role": "tool", "tool_name": name, "content": line or "Started. The result will be told later."} for (name, _), line in zip(used, lines)]
        if self.tools.then == "offline":
            self._say(turn, [self._manners.say("goodbye", self.lang)])
            return
        self._tell(turn, [line for line in lines if line])
        self.tools.gate.extend()

    def _decide(self, turn: Turn, yes: bool) -> None:
        pending = self.tools.gate.take()
        self._emit("confirm", None)
        line = "That question has lapsed. Please ask me again." if not pending else pending.action() if yes else "Very well. I have left it alone."
        self._stay_awake()
        self._remember("assistant", self._tell(turn, [line]))
        self.tools.gate.extend()
        unfinished, self._unfinished = self._unfinished, None
        if yes and pending and unfinished and not self.tools.gate.pending and not turn.cancelled.is_set():
            self._remember("user", f"Yes. Now do what is left of this request, if anything: {unfinished[0]}")
            self._work(turn, *unfinished)

    def _answer_clap(self, turn: Turn) -> None:
        """After a long silence claps are an entrance, with the song. Otherwise a few words will do."""
        now = time.monotonic()
        quiet, since, self._last_clap = now - self._last_talk, now - self._last_clap, now
        self._deaf_to_claps = now + self.settings.clap_cooldown
        self._stay_awake()
        if quiet >= self.settings.entrance_minutes * 60:
            self._greet(turn)
            return
        self._emit("user", "")
        self._say(turn, [self._manners.answer_clap(self.lang, since, self.tools.busy, self._watch.gpu_hot)])

    def _greet(self, turn: Turn) -> None:
        """Start the user's song, then greet over it."""
        if self.settings.greeting_song:
            line = self.tools.call("play_music", {"path": "my song"})
            if not line.startswith("Playing"):
                self._tell(turn, [line])
                return
            if turn.cancelled.wait(4):
                return
        news = [*briefing(self.tools.reminders.upcoming(3, hours=16)), *self.tools.unfinished()] if self.settings.briefing else []
        self._say(turn, [part_of_day(self.lang), *news, self._manners.say("entrance", self.lang)])

    @property
    def _character(self) -> str:
        return system_prompt(self.lang) + self.tools.memory.prompt()

    # Speaking

    def _messages(self, text: str, lang: str, extra: str = "") -> list[dict]:
        return [{"role": "system", "content": self._character + extra}, *self._history[:-1],
                {"role": "user", "content": f"{text}\n{LANGUAGE_NOTE[lang]}{self.tools.memory.relevant(text)}"}]

    def _remember(self, role: str, text: str) -> None:
        self._history.append({"role": role, "content": text})
        self._history = self._history[-self.settings.history_messages :]
        while self._history and self._history[0]["role"] != "user":  # never start inside a tool exchange
            self._history.pop(0)

    @staticmethod
    def _timed(turn: Turn, stream: Iterable[str]) -> Iterator[str]:
        for piece in stream:
            turn.times.setdefault("first_token", time.perf_counter())
            yield piece

    @staticmethod
    def _sentences(pieces: Iterable[str]) -> Iterator[str]:
        splitter = SentenceSplitter()
        for piece in pieces:
            yield from splitter.feed(piece)
        yield from splitter.flush()

    def _tell(self, turn: Turn, lines: Iterable[str]) -> str:
        """Speak sentences that tools or the program wrote."""
        return self._say(turn, [part for line in lines for piece in line.splitlines() if piece for part in self._sentences([piece])])

    def _say(self, turn: Turn, sentences: Iterable[str], lang: str | None = None) -> str:
        """Speak sentences as they arrive, wait for the end, and return what was actually said."""
        lang = lang or self.lang
        address = self.tools.memory.address
        self._said = ""
        waiting: queue.Queue[str | None] = queue.Queue()
        spoken: list[tuple[str, int]] = []
        voice = threading.Thread(target=self._voice, args=(turn, lang, waiting, spoken), name="tts", daemon=True)
        voice.start()
        try:
            for sentence in sentences:
                if turn.cancelled.is_set():
                    break
                if self._said and _OFFER.fullmatch(sentence.strip()):
                    continue  # the small model cannot stop itself from asking this
                if address:
                    sentence = re.sub(r"\bsir\b", address, sentence)
                    sentence = sentence[:1].upper() + sentence[1:]
                self._said += " " + sentence
                waiting.put(sentence)
        finally:
            waiting.put(None)
        voice.join()

        played = turn.times.get("played", 0)
        while self.speaker.busy and not turn.cancelled.is_set():
            played = self.speaker.played
            time.sleep(0.02)
        self._report(turn)
        if turn.cancelled.is_set():
            return " ".join([*(t for t, start in spoken if start <= played), "[interrupted]"])
        self._stay_awake()
        return " ".join(t for t, _ in spoken)

    def _voice(self, turn: Turn, lang: str, waiting: queue.Queue, spoken: list) -> None:
        pause = np.zeros(int(24000 * self.settings.sentence_pause), np.float32)
        try:
            while (sentence := waiting.get()) is not None:
                if turn.cancelled.is_set():
                    continue
                started = False
                for audio in self.tts.stream(sentence, lang):
                    if turn.cancelled.is_set():
                        break
                    if len(audio):
                        self._play(turn, audio, sentence if not started else "", spoken)
                        started = True
                if started and not turn.cancelled.is_set():
                    self.speaker.play(pause, 24000)
        except Exception as error:
            log.exception("speech failed")
            turn.cancelled.set()
            self._emit("error", str(error))

    def _play(self, turn: Turn, audio: np.ndarray, sentence: str, spoken: list) -> None:
        """Play one piece. sentence is given with its first piece."""
        if "first_audio" not in turn.times:
            turn.times["first_audio"] = time.perf_counter()
            self.speaker.duck(False)  # the user wants the song as loud as LUK
            self._emit("state", "speaking")
        turn.times["played"] = self.speaker.played
        start = self.speaker.queued
        self.speaker.play(audio, 24000)
        if turn.cancelled.is_set():  # interrupted between the check and the play
            self.speaker.stop()
        elif sentence:
            spoken.append((sentence, start))
            self._emit("luk", " ".join(t for t, _ in spoken))

    def _report(self, turn: Turn) -> None:
        t = turn.times
        if "first_audio" in t and "transcribed" in t:
            metrics = {k: round(1000 * (t[k] - t["heard_end"])) for k in ("transcribed", "first_token", "done", "first_audio") if k in t}
            log.info("ms after the user stopped speaking: %s", metrics)
            self._emit("metrics", metrics)
