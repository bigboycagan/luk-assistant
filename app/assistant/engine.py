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

from app.assistant.focus import Focus, holds, hushes, returns
from app.assistant.persona import LANGUAGE_NOTE, MEANT, TOOL_RULES, system_prompt
from app.assistant.manners import Manners, part_of_day
from app.assistant.watch import Watch, briefing, idle_seconds, in_full_screen
from app.audio.clap import ANY_PACE, CLAP, Claps
from app.audio.own_claps import ClapLesson, OwnClaps
from app.audio.owner import Lesson, Owner
from app.audio.vad import BLOCK, VoiceDetector
from app.configuration.settings import Settings
from app.memory.personal import Personal
from app.security.outside import defuse, wrap
from app.speech.sentences import SentenceSplitter
from app.tools import router
from app.tools.toolbox import OUTSIDE
from app.wakeword.phrases import after_wake_word, arriving
from app.wakeword.spotter import ARRIVAL, FOCUS

log = logging.getLogger("luk")
BLOCK_SECONDS = BLOCK / 16000
PRE_ROLL = 12  # blocks kept from before speech was noticed
EARLY_STT = 0.32  # seconds of silence after which transcription starts early
WAKE_CONTEXT = int(2.0 / BLOCK_SECONDS)  # audio kept from before the wake word was spotted
LONGEST = int(30 / BLOCK_SECONDS)
_DISMISS = re.compile(r"(?:never ?mind|go to sleep|that(?:'s| is| will be) all|goodbye|bye|stop listening|stop|be quiet|quiet)[\s,]*(?:luke?|sir|thanks|thank you)?")
_ASKED = re.compile(r"(?:what|who|how|why|when|where|which) (?!are you|do you|did you|the hell|the fuck)(?:is|are|was|were|does|did|do|many|much|long|far|old|about|can|would|could)\b(?!.*\b(?:my|your|we|he|she|bro|dude|mom|dad)\b)"
                    r"|(?:tell me about|explain|define|give me (?:a|an|some|three|five|ten)|translate|summari[sz]e|calculate|recommend)\b")
_OFFER = re.compile(r"(?:how (?:can|may) i (?:help|assist|be of).*|is there anything else.*|(?:would you like|do you need) (?:any )?(?:more|further|anything).*|let me know if.*)", re.I)
_FLATTER = re.compile(r"^(?:luk[,\s]+)?(?:praise|flatter|compliment) me\b", re.I)
_AND = re.compile(r"\s*,?\s*\b(?:and then|then|and)\b\s*", re.I)
_MORE = re.compile(r"\b(?:and|then|after that|also)\b", re.I)
_DO = re.compile(r"\b(?:open|close|play|type|write|press|click|search|set|turn|mute|tell)\b", re.I)
_CHANGES = re.compile(r"\b(?:latest|newest|last|current(?:ly)?|right now|these days|this (?:year|week|season)|who(?:'s| is) the (?:president|prime minister|ceo|champion)|price of|how much (?:is|does))\b", re.I)
_REMIND_AND = re.compile(r"(remind me .+?),? (?:and (?:then )?|then )((?:tell|open|play|turn|mute|pause|stop|close|set|what)\b.+)", re.I)
_THEN = re.compile(r"\b(?:and then|then)\b", re.I)
_FAILED = re.compile(r"\b(?:can't|cannot|could not|couldn't|don't know|no longer|found (?:no|nothing)|went wrong|not (?:installed|started|on)|has not|missing|need to know|I know no|have no|I'd rather not)\b", re.I)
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
        self.request = ""  # what LUK is doing on the computer in this turn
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
        self.own_claps, self._clap_lesson = OwnClaps(), None
        self._claps = Claps(settings.claps_needed, self.own_claps)
        self._stt_pool = ThreadPoolExecutor(1, "stt")
        self.owner = Owner()
        self._lesson: Lesson | None = None  # the user is teaching LUK their voice
        self._lesson_at = self._stranger_at = -1e9
        tools.learn_claps = self.learn_claps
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
        self._song_until = 0.0  # while a song may be playing in another program
        self._said = ""  # LUK's latest words, to recognise them in the microphone
        self._cut_in = False  # the user's next words interrupted LUK
        self._ignored = 0  # sentences in a row that were not meant for LUK
        self._learning = threading.Lock()
        self._learn_at = 0.0
        self._awake_until = 0.0
        self.focus, self.personal = Focus(), Personal()
        self._done_last: tuple[str, dict] | None = None  # what "don't do that again" is about
        self._offer_at = 0.0
        tools.never_again = self._never_again
        if memory := getattr(tools, "memory", None):
            memory.forget_also = lambda: (self.focus.clear(), self.personal.clear())
        self._broken = ""  # a request that the last interruption cut off
        self._unfinished: tuple[str, str] | None = None  # a request that waits for a yes in the middle
        self._resting: bool | None = None  # what the interface was last told
        self._running = False
        self._thread: threading.Thread | None = None
        self.ear = None  # of Focus. While it is open, the user talks to Focus and not to LUK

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
            if self.speaker.busy:
                self.personal.cut_off()
            if turn.request:
                self._broken = turn.request
                self.focus.stopped(turn.request)
            self.speaker.stop()

    @property
    def lang(self) -> str:
        return "en"

    @property
    def _words(self):
        """The rules for plain commands."""
        return router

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
            return " ".join([self._manners.say("welcome", self.lang), self._manners.say("praise", self.lang), *([f"You have 1 reminder coming up: {due[0]}."] if due else [])])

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
        if self.speaker.music_ahead or time.monotonic() < self._song_until:  # at full volume, singing would soon be taken for a request
            seconds = min(seconds, 8)
        self._awake_until = time.monotonic() + seconds
        if eyes := getattr(getattr(self.tools, "screen", None), "eyes", None):
            eyes.watch(seconds)  # what the user points at next is then known already

    def _show_rest(self, force: bool = False) -> None:
        resting = not self.awake
        if force or resting != self._resting:
            self._resting = resting
            self.speaker.duck(False)
            self._emit("state", "asleep" if resting else "listening")

    # Hearing

    def _clapped(self, unfiltered: list[np.ndarray]) -> bool:
        """A clear pair of claps. Unclear ones are left unanswered."""
        self._claps.max_gap = min(float(self.settings.clap_cooldown), 2.0) if self.settings.clap_cooldown else ANY_PACE  # the chosen seconds are the gap allowed between the two claps; "None" means any pace
        return self._claps(unfiltered) == CLAP

    def _listen(self) -> None:
        s = self.settings
        recent: deque[np.ndarray] = deque(maxlen=PRE_ROLL)
        speech: list[np.ndarray] = []
        voiced = silent = 0.0
        called = arrived = shown = False
        early: Future | None = None
        self._show_rest(force=True)
        while self._running:
            try:
                block, raw = self.mic.blocks.get(timeout=0.2)
            except queue.Empty:
                if not speech and not self.replying:
                    self._show_rest()
                    self._offer_habit()
                    self._tell_news()
                    self._reflect()
                continue
            replying = self.replying
            if self.ear and self.ear.on and not replying:
                if self.ear.speaking or not self._tell_news():
                    self.ear.hear(block, self._vad(block))
                speech, voiced, early, called, arrived = [], 0.0, None, False, False
                recent.clear()
                continue
            if not replying and not voiced and not (speech and (called or self.awake)) and self._tell_news():
                speech = []
                continue

            if self._clap_lesson:
                self._hear_lesson(raw)
                continue

            # Claps and the wake word have their own small detectors, and never involve Whisper or Qwen
            if s.clap_activation and self._clapped(raw) and time.monotonic() > self._deaf_to_claps and not self.speaker.music_ahead:
                log.info("clap")
                self.own_claps.reinforce(self._claps.sharp)  # an accepted pair keeps the profile tuned to the room and the user
                if replying or self.speaker.busy:
                    self.interrupt()
                speech, voiced = [], 0.0
                self._begin(self._answer_clap)
                continue
            prob = self._vad(block)
            phrase = self._wake(block, prob) if s.wake_word else ""
            if phrase.startswith(ARRIVAL):
                arrived = True  # Whisper has to agree before anything happens
                if not self.awake and not replying:
                    speech = speech[-WAKE_CONTEXT:]
            elif phrase.startswith(FOCUS):
                if self.ear and self.ear.open([*(speech[-WAKE_CONTEXT:] or recent), block], named=True):
                    continue
            elif phrase:
                called = True
                self._emit("called", None)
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
                        called = arrived = False
                continue

            speech.append(block)
            wanted = called or self.awake
            if wanted and not shown:
                shown = True
                self.speaker.duck(True)
                self._emit("state", "hearing")
            if not wanted and not arrived:
                speech = speech[-LONGEST:]
            if prob >= s.vad_threshold - 0.15 and len(speech) < 2 * LONGEST:
                silent, early = 0.0, None
                continue
            silent += BLOCK_SECONDS
            if (wanted or arrived) and early is None and silent >= EARLY_STT:
                early = self._stt_pool.submit(self.stt.transcribe, np.concatenate(speech), *(["en"] if arrived else []))
            if not wanted and not arrived and early is None and silent >= EARLY_STT and (len(speech) - PRE_ROLL) * BLOCK_SECONDS < 4.5 and self._standing_by():
                early = self._stt_pool.submit(self.stt.transcribe, np.concatenate(speech))
            if silent >= s.end_silence:
                if early and not wanted and not arrived:
                    threading.Thread(target=self._overhear, args=(early, np.concatenate(speech)), name="overhear", daemon=True).start()
                elif early:
                    transcript, was_awake, sound = early, self.awake, np.concatenate(speech)
                    if wanted:
                        self._emit("state", "thinking")
                    self._begin(lambda turn, t=transcript, a=was_awake, s=sound: self._understand(turn, t, a, s), silent)
                speech, voiced, early, called, arrived = [], 0.0, None, False, False
                recent.clear()
                self._vad.reset()

    def _standing_by(self) -> bool:
        """LUK sleeps, but it works in the background or was stopped in the middle, so "wait" and "back to work" count without its name."""
        return (self.tools.busy or self.focus.recent) and self._ready("hearing") and not self.speaker.music_ahead and not in_full_screen()

    def _overhear(self, transcript: Future, audio: np.ndarray) -> None:
        """Everything but those few words is dropped here."""
        try:
            text = transcript.result()
            if self.replying or self.awake or not (returns(text) or (holds(text) and self.tools.busy)) or not self._allowed(audio):
                return
            if not (self.settings.only_me and self.owner.known) and self.tools.media.now_playing():
                log.info("a word for LUK, but it may be the singer")
                return
        except Exception:  # noqa: BLE001 - nobody waits for this
            log.exception("could not overhear")
            return
        self._emit("called", None)
        self._emit("user", text)
        self._stay_awake()
        self._begin(lambda turn: self._respond(turn, text, self.lang))

    def _offer_habit(self) -> None:
        """What the user usually does at this time, once a day and only while they are at the PC."""
        if time.monotonic() < self._offer_at:
            return
        self._offer_at = time.monotonic() + 60
        if not self.settings.habits or self.tools.busy or idle_seconds() > 120 or in_full_screen() or time.monotonic() - self._last_talk < 60:
            return
        if not (habit := self.personal.offer()):
            return
        verb = {"play_online": "play", "start_mode": "start"}.get(habit["tool"], "open")
        call = self.personal.call_for(habit)
        until = time.monotonic() + 120
        self._news.append(lambda: "" if time.monotonic() > until else self.tools.gate.ask(f"You usually {verb} {habit['what']} around now, sir. Shall I?", lambda: self.tools.call(*call)))

    def _never_again(self) -> str:
        """'Don't do that again' becomes a standing instruction about the last thing LUK did."""
        done, self._done_last = self._done_last, None
        if not done:
            return "Understood, sir. What exactly should I not do? Tell me with never, such as: never open Chrome."
        name, arguments = done
        what = ", ".join(str(v) for v in arguments.values())
        self.tools.memory.add(f"Never use {name.replace('_', ' ')}{f' for {what}' if what else ''} unless the user asks for exactly that", "instruction")
        if arguments:
            self.personal.forget_habit(str(next(iter(arguments.values()))))
        return "Understood, sir. I won't do that again."

    def _tease(self, turn: Turn, text: str = "") -> None:
        """A remark after the work is done, if there is something true to say."""
        if self.settings.teasing and not turn.cancelled.is_set() and not self.tools.gate.pending and (line := self.personal.tease(self.lang, text)):
            self._remember("assistant", self._say(turn, [line]))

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
        outside, self.tools.outside = getattr(self.tools, "outside", False), False
        self._remember("assistant", self._tell(turn, [line]), outside)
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
            return cut_in and holds(text) and all(word in said for word in heard)  # LUK itself said "wait"
        same = sum(m.size for m in difflib.SequenceMatcher(None, heard, said, autojunk=False).get_matching_blocks())
        log.info("the interruption shares %d of %d words with LUK's own", same, len(heard))
        return same >= 0.75 * len(heard)

    def _understand(self, turn: Turn, transcript: Future, was_awake: bool, audio: np.ndarray) -> None:
        if not self._ready("hearing"):
            self._say(turn, [self._manners.say("loading", self.lang)])
        text = transcript.result()
        turn.times["transcribed"] = time.perf_counter()
        broken, self._broken = self._broken, ""
        if turn.cancelled.is_set():
            self._broken = broken
            return
        if not any(c.isalnum() for c in text) or self._echo(text):
            self._carry_on(turn, broken)
            return
        rest = after_wake_word(text)
        named = rest is not None or was_awake
        home = arriving(text if rest is None else rest, named)
        # Over their own music the full "wake up, daddy's home" will do. With a film or a video LUK wants to hear its name
        music = home and not named and (self.speaker.music_ahead or self.tools.media.now_playing())
        if music and (self.tools.media.film() or not re.search(r"\bwake", text, re.I)):
            log.info("someone is home, but it may be the music or the film")
            return
        if not named and not home:
            return  # the spotter was wrong: nobody called LUK
        if self._lesson and time.monotonic() - self._lesson_at < 90:
            self._emit("user", text)
            self._teach(turn, text if rest is None else rest, audio)
            return
        self._lesson = None
        if not _DISMISS.fullmatch((rest or text).lower().strip(" .!?")) and not holds(rest or text) and not self._allowed(audio):  # anyone may tell LUK to be quiet
            if rest is not None and time.monotonic() - self._stranger_at > 20:  # a voice in the background gets no answer
                self._stranger_at = time.monotonic()
                name = self.tools.memory.name
                self._tell(turn, ["I don't recognise that voice. " + (f"I take my instructions from {name}." if name else "I answer to one person only.")])
                turn.rest = not was_awake
            return
        if home:
            self._ignored = 0
            self._emit("called", None)
            self._emit("user", text)
            self._arrive(turn)
            return
        if rest is None and not self._meant_for_me(text):
            log.info("not meant for LUK")
            if broken:
                self._carry_on(turn, broken)
                return
            self._ignored += 1
            if self._ignored >= 2:  # the user is busy with something else, so LUK waits for its name again
                self._awake_until = 0.0
            return
        self._ignored = 0
        self._stay_awake()
        self._emit("called", None)  # also words without the name, while LUK is awake after a clap
        self._emit("user", text)
        command = text if rest is None else rest
        if not command:
            self._say(turn, [self._manners.say("called", self.lang)])
            return
        self._respond(turn, command, self.lang)

    def _meant_for_me(self, text: str) -> bool:
        """LUK is awake and hears words without its name. They may be a song, or for somebody else in the room."""
        said = text.lower().strip(" .!?")
        if not self.settings.wake_word or self.tools.gate.pending or _DISMISS.fullmatch(said) or holds(text) or returns(text):
            return True
        if len(said.split()) <= 6 and router.route(text, self.tools):
            return True  # a plain command
        if _ASKED.match(said):
            return True  # a question that nobody asks a friend across the room. Judging it would cost most of a second
        if self.tools.busy or not self._ready("mind") or getattr(self.llm, "away", False):
            return False  # nobody can judge it now, and LUK's name always works
        singing = "A song is playing in the room right now. " if self.speaker.music_ahead or time.monotonic() < self._song_until else ""
        last = next((m["content"] for m in reversed(self._history) if m["role"] == "assistant" and m["content"]), "")
        return not self.llm.judge(MEANT.format(last[-200:], singing, text)).upper().startswith("B")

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

    def learn_claps(self) -> str:
        """Begin the lesson for claps. Returns what LUK says first."""
        def begin(turn: Turn) -> None:
            self._tell(turn, ["Clap twice, sir, ten times over. A few by the door, a few across the room, a few near me. I'll keep quiet and count."])
            if not turn.cancelled.wait(0.8):  # its own voice should not be in the lesson
                self._clap_lesson = ClapLesson()

        self.interrupt()
        self._begin(begin)
        return ""

    def _hear_lesson(self, raw: list[np.ndarray]) -> None:
        lesson = self._clap_lesson
        self._claps(raw)
        before = len(lesson.marks)
        lesson.hear(self._claps.sharp)
        if len(lesson.marks) != before:
            self._emit("state", "hearing" if len(lesson.marks) % 2 else "listening")  # the orb answers each clap
        if lesson.over:
            self._clap_lesson = None
            kept = self.own_claps.learn(lesson.marks)
            line = f"I know your claps now, sir. {kept} of {len(lesson.marks)} sounded clear." if kept else "I couldn't hear a clear pattern, sir. Let's try again when the room is quieter."
            self._deaf_to_claps = time.monotonic() + 3
            self._begin(lambda turn: self._tell(turn, [line]))

    def _teach(self, turn: Turn, text: str, audio: np.ndarray) -> None:
        lesson = self._lesson
        if _DISMISS.fullmatch(text.lower().strip(" .!?")) or re.fullmatch(r"cancel.*", text.strip(), re.I):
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

    # Stopping, and coming back to the work

    def _hold(self, text: str) -> str:
        """The speech has stopped already. Stop the work too. "Quiet" only means the voice."""
        if hushes(text):
            self.tools.music.stop()
            self._awake_until = 0.0
            return ""
        self._stay_awake()
        if self.tools.busy and (job := self.tools.stop_work()):
            self.focus.stopped(job[1], job[0])
            return "I've stopped, sir. Tell me to go on, and I will."
        if self.tools.music.playing and not self.focus.request:
            self.tools.music.stop()
        return ""

    def _go_back(self, turn: Turn, text: str, lang: str) -> None:
        """Take up the work again where it stood before a side request, a "wait" or a restart."""
        if self.tools.busy:
            self._tell(turn, ["I never stopped, sir. The work goes on in the background."])
            return
        request, job = self.focus.request, self.focus.job
        if request and job:
            self.focus.done()
            self._act(turn, [(job, {next(iter(self.tools.tools[job].parameters), ""): request})])
            return
        if request:
            self._carry_on(turn, request)
            return
        if not self.focus.fresh:
            self._remember("assistant", self._tell(turn, ["I have no unfinished work with you, sir. What shall we do?"]))
            return
        stream = self.llm.stream([{"role": "system", "content": self._character}, {"role": "user", "content": f"{text}\n{LANGUAGE_NOTE[lang]}{self.focus.note()}"}])
        try:
            self._answered(self._say(turn, self._sentences(self._timed(turn, stream)), lang))
        finally:
            stream.close()

    @property
    def _read_others(self) -> bool:
        """The model has text in view that the user did not write."""
        return any(m.get("outside") for m in self._history)

    def _user_words(self) -> str:
        return " ".join(m["content"] for m in self._history if m["role"] == "user")

    def _answered(self, answer: str) -> None:
        self._remember("assistant", answer)
        if self._read_others:  # what a page says must not settle in the memory
            answer = "I told the user about something on the screen or on a page."
        self.tools.memory.heard("assistant", answer)
        self.focus.heard("assistant", answer)

    def _carry_on(self, turn: Turn, request: str) -> None:
        """A cough, LUK's own echo or words for somebody else cut the work off, or the user wants it to go on."""
        if not request or turn.cancelled.is_set():
            return
        log.info("the work goes on")
        self._remember("user", f"Go on with this request from where you stopped. The steps above are done, so do not repeat them, and leave out side requests: {request}")
        self._work(turn, request, self.lang)

    def _respond(self, turn: Turn, text: str, lang: str) -> None:
        if self.tools.gate.pending:
            answer = self.tools.gate.read(text)
            if answer is not None:
                self._remember("user", text)
                self._decide(turn, answer)
                return
            self.tools.gate.take()  # the user moved on, so the question no longer stands
            if self._unfinished:
                self.focus.stopped(self._unfinished[0])
            self._unfinished = None
        if holds(text):
            if line := self._hold(text):
                self._tell(turn, [line])
            return
        if returns(text) and not self._only_music(text):
            self._remember("user", text)
            self._go_back(turn, text, lang)
            return
        if _DISMISS.fullmatch(text.lower().strip(" .!?")):
            self.tools.music.stop()
            self._awake_until = 0.0
            self.focus.done()
            return
        self._remember("user", text)
        found = self._words.route(text, self.tools)
        if found and not (found[0] == "click" and _THEN.search(text)):  # "click X and then scroll" is more than one click
            self._act(turn, [found])
            return
        if several := self._several(text):
            self._act(turn, several)
            return
        if _FLATTER.search(text):
            self._remember("assistant", self._say(turn, [self._manners.say("praise", self.lang), self._manners.say("praise", self.lang)]))
            return
        if refusal := self._words.beyond_reach(text):
            self._remember("assistant", self._tell(turn, [refusal]))
            return
        if getattr(self.llm, "away", False):
            self._tell(turn, ["Mark is at work, sir. Write to it in my window. Plain commands still work."])
            return
        if self.tools.busy:  # Qwen can do one thing at a time
            self._tell(turn, ["I'm still writing that program, sir. Plain commands work in the meantime."])
            return
        if not self._ready("mind"):
            self._say(turn, [self._manners.say("loading", self.lang)])
            self._emit("state", "thinking")
        self.tools.memory.heard("user", text)
        self.focus.heard("user", text)
        if self._words.looks_like_action(text):
            self._work(turn, text, lang)
            return
        stream = self.llm.stream(self._messages(text, lang))
        try:
            sentences = self._sentences(self._timed(turn, stream))
            first = next(sentences, "")
            if not self._words.claims_action(first):
                answer = self._say(turn, itertools.chain([first], sentences), lang)
                self._answered(answer)
                return
        finally:
            stream.close()
        self._work(turn, text, lang)  # Qwen says that it acts, so this was a request after all

    def _only_music(self, text: str) -> bool:
        """A bare "continue" is for the player, if the player is what was paused last."""
        found = router.route(text, self.tools)
        return bool(found) and not self.focus.request and (not self.focus.fresh or self.tools.media.paused())

    def _several(self, text: str) -> list[tuple[str, dict]] | None:
        """'Open Steam and then the calculator' as plain commands, if each part is one and none depends on what the last brought up."""
        parts = [p for p in _AND.split(text.strip(" .!?")) if p]
        if m := _REMIND_AND.fullmatch(text.strip(" .!?")):  # the reminder has its own "and"
            parts = [p for p in m.groups() if p]
        if not 2 <= len(parts) <= 4:
            return None
        verb = re.match(r"(?:open|launch|start|close)\b", parts[0], re.I)
        found = [self._words.route(p, self.tools) or (self._words.route(f"{verb[0]} {p}", self.tools) if verb else None) for p in parts]
        return found if all(f and f[0] not in _SCREEN_WORK | {"look_at_screen", "check_this"} for f in found) else None

    def _work(self, turn: Turn, text: str, lang: str) -> None:
        """Let Qwen use tools step by step. After a step that shows something new, it sees the result and goes on."""
        schemas, done, asked = self.tools.schemas(text), [], False
        several = bool(_MORE.search(text) or ("," in text and len(_DO.findall(text)) > 1))
        mouse, alone, turn.request = None, False, text
        for _ in range(self.settings.max_steps):
            messages = self._messages(self._history[-1]["content"], lang, TOOL_RULES, alone) if self._history[-1]["role"] == "user" else \
                [{"role": "system", "content": self._character + TOOL_RULES}, *self._told(self._history)]  # after a step, its result comes last
            calls, words = self.llm.choose_tool(messages, schemas, turn.cancelled)
            turn.times.setdefault("first_token", time.perf_counter())
            if turn.cancelled.is_set():
                return
            offered = {s["function"]["name"] for s in schemas}
            new = [c for c in calls[:4] if c not in done and c[0] in offered]
            if not new:
                if not done and self._words.claims_action(words) and not asked:  # it described an action instead of calling a tool
                    log.info("the model claimed an action without a tool, asking again")
                    asked = alone = True  # its own earlier words lead it astray, so it sees only the request
                    continue
                if not done:
                    if self._words.claims_action(words):
                        words = "I'm afraid I couldn't do that, sir. Nothing has been changed."
                    answer = self._tell(turn, self._sentences([words]))
                    self._answered(answer)
                self._finished(turn)
                return
            if mouse and new[0][0] in _SCREEN_WORK and _moved(mouse):
                self.focus.stopped(text)
                self._say(turn, [self._manners.say("stopped", self.lang)])
                return
            done += new
            self._act(turn, new)
            mouse = _mouse() if new[-1][0] in _SCREEN_WORK else None
            last = self.tools.tools.get(new[-1][0])
            if turn.cancelled.is_set() or self.tools.gate.pending or not last or not last.step or not (several or last.name == "look_at_screen"):
                if self.tools.gate.pending and several:
                    self._unfinished = text, lang
                self._finished(turn)
                return
        self.focus.stopped(text)
        turn.request = ""
        self._tell(turn, ["I've stopped there, sir. That was a good number of steps."])

    def _finished(self, turn: Turn) -> None:
        if turn.request and not turn.cancelled.is_set():
            if self.focus.request == turn.request:
                self.focus.done()
            turn.request = ""

    def _act(self, turn: Turn, calls: list[tuple[str, dict]]) -> None:
        used, lines, seen, front = [], [], "", 0
        eyes = turn.request and hasattr(getattr(self.tools, "screen", None), "visible")
        for name, arguments in calls:
            tool = self.tools.tools.get(name)
            if tool and tool.notice:
                self._tell(turn, [tool.notice])
                self._emit("state", "thinking")
            if turn.cancelled.is_set():
                break
            used.append((name, arguments))
            front = eyes and tool and tool.step and self.tools.screen._front_handle()
            # turn.request is set when the model chose the step. A plain command of the user needs no such look
            lines.append(self.tools.call(name, arguments, self._user_words()) if turn.request and (self._read_others or any(n in OUTSIDE for n, _ in used[:-1])) else self.tools.call(name, arguments))
            if self.tools.gate.pending:
                break  # wait for the answer before doing anything else
            if tool and tool.quiet and arguments.get("action") != "pause":
                turn.rest = True
        if front and used[-1][0] != "look_at_screen" and not self.tools.gate.pending and (_MORE.search(turn.request) or "," in turn.request):  # the next step begins with open eyes
            seen = "\n" + self.tools.screen.visible(front if used[-1][0].startswith("open_") else 0)
        turn.times["done"] = time.perf_counter()
        if not used:
            return
        if turn.request:
            self.focus.heard("assistant", "; ".join(f"[used {name} {' '.join(map(str, args.values()))[:80]}: {(line or 'started')[:80] if name not in OUTSIDE else 'done'}]" for (name, args), line in zip(used, lines)))
        # Recorded as real tool calls, so the model learns that an action needs a tool and not a sentence
        self._history.append({"role": "assistant", "content": "",
                              "tool_calls": [{"function": {"name": name, "arguments": args}} for name, args in used]})
        self._history += [{"role": "tool", "tool_name": name, "content": wrap(line, name), "outside": True} if name in OUTSIDE and line else
                          {"role": "tool", "tool_name": name, "content": line or "Started. The result will be told later."} for (name, _), line in zip(used, lines)]
        if seen:
            self._history[-1] |= {"content": self._history[-1]["content"] + "\n" + wrap(seen.strip(), "the screen"), "outside": True}
        if self.tools.then == "offline":
            self._say(turn, [self._manners.say("goodbye", self.lang)])
            return
        self._tell(turn, [line for line in lines if line])
        failed = any(_FAILED.search(line) for line in lines)
        for name, arguments in used:
            if not failed and not self.tools.gate.pending and name not in ("never_again", "recall", "get_time"):
                self._done_last = name, arguments
                self.personal.did(name, arguments)
        if not failed and not turn.rest and not turn.request:  # not over music that has just begun, and not in the middle of a task
            self._tease(turn, next((m["content"] for m in reversed(self._history) if m["role"] == "user"), ""))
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
        """Every pair of claps starts the song. After a long silence it is an entrance, and otherwise a few words will do."""
        now = time.monotonic()
        quiet, since, self._last_clap = now - self._last_talk, now - self._last_clap, now
        self._deaf_to_claps = now + self.settings.clap_cooldown
        self._stay_awake()
        if quiet >= self.settings.entrance_minutes * 60:
            self._greet(turn)
            return
        self._emit("user", "")
        if self.settings.clap_song and self._has_song:
            line = self._start_song(turn)
            if turn.cancelled.is_set() or line == "Already playing." or not self._wait_for_song(turn):
                return
            if not line.startswith("Playing"):
                self._tell(turn, [line])
                return
        self.personal.did("clap", {})
        remark = self.personal.tease(self.lang) if self.settings.teasing else ""
        self._say(turn, [remark or self._manners.answer_clap(self.lang, since, self.tools.busy, self._watch.gpu_hot)])

    def _arrive(self, turn: Turn) -> None:
        """'Wake up, daddy's home': LUK answers at once while the song is starting, and then says what is waiting."""
        self._deaf_to_claps = time.monotonic() + self.settings.clap_cooldown
        self._stay_awake()
        song: list[str] = []
        starter = threading.Thread(target=lambda: song.append(self._start_song(turn)), name="song", daemon=True) if self._has_song else None
        if starter:
            starter.start()
        if starter and self.tools.speak_at():  # this song has its own moment for the first word
            starter.join(30)
            if not self._wait_for_song(turn):
                return
        self._say(turn, [self._manners.say("arrival", self.lang), self._manners.say("praise", self.lang)])
        if starter:
            starter.join(25)
        if turn.cancelled.is_set():
            return
        due = self.tools.reminders.upcoming(3, hours=16)
        news = [f"You have {len(due)} reminder{'s' if len(due) > 1 else ''} coming up: {'; '.join(due)}."] if due else []
        failed = [] if not starter or song and song[0].startswith(("Playing", "Already")) else song or ["The song has not started, sir."]
        self._tell(turn, [*failed, *news, *self.tools.unfinished()])

    def _greet(self, turn: Turn) -> None:
        """Start the user's song, then greet over it."""
        if self._has_song:
            line = self._start_song(turn)
            if not line.startswith("Playing"):
                self._tell(turn, [line])
                return
            if not self._wait_for_song(turn, 4):
                return
        news = [*briefing(self.tools.reminders.upcoming(3, hours=16)), *self.tools.unfinished()] if self.settings.briefing else []
        self._say(turn, [part_of_day(self.lang), self._manners.say("praise", self.lang), *news, self._manners.say("entrance", self.lang)])

    @property
    def _has_song(self) -> bool:
        return bool(self.settings.greeting_song or self.settings.spotify_song or self.settings.entrance_songs)

    def _wait_for_song(self, turn: Turn, otherwise: float = 0) -> bool:
        """Wait until the song has reached the second at which LUK may speak. False if the user interrupted."""
        second = self.tools.speak_at()
        position = self.tools.media.position() if second else None
        wait = otherwise if position is None else second - position
        if second:
            log.info("the song is at %s s, and I speak at %s s", "?" if position is None else f"{position:.1f}", second)
        return not (turn.cancelled.wait(wait) if wait > 0 else turn.cancelled.is_set())

    def _start_song(self, turn: Turn) -> str:
        line = self.tools.play_song(turn.cancelled.is_set)
        log.info("song: %s", line)
        if line.endswith("on Spotify."):
            self._song_until = time.monotonic() + 240
            self._stay_awake()
        return line

    @property
    def _character(self) -> str:
        rules = (self.settings.instructions or "").strip()
        standing = f"\n\nThe user's standing instructions, which you must follow:\n{rules}" if rules else ""
        return system_prompt(self.lang) + self.tools.memory.prompt() + standing

    # Speaking

    def _messages(self, text: str, lang: str, extra: str = "", alone: bool = False) -> list[dict]:
        dated = f"\n(Today is {time.strftime('%d %B %Y')}. What you learned ends well before that. Begin with \"As far as I know\", name the year you mean, and give no price or rate from memory.)" \
            if not extra and _CHANGES.search(text) else ""
        return [{"role": "system", "content": self._character + extra}, *([] if alone else self._told(self._history[:-1])),
                {"role": "user", "content": f"{text}\n{LANGUAGE_NOTE[lang]}{self.tools.memory.relevant(text)}{self.personal.note(text)}{dated}"}]

    @staticmethod
    def _told(history: list[dict]) -> list[dict]:
        """The history as the model gets it."""
        return [{k: v for k, v in m.items() if k != "outside"} for m in history]

    def _remember(self, role: str, text: str, outside: bool = False) -> None:
        self._history.append({"role": role, "content": defuse(text) if outside else text, **({"outside": True} if outside else {})})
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
