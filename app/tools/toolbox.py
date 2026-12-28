"""All tools in one place, and the only way to run one."""
import datetime
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from app.configuration.settings import Settings
from app.llm.ollama import Stopped
from app.memory.memory import Memory
from app.memory.store import Store
from app.security.outside import asked_for, shown
from app.security.permissions import PermissionGate
from app.tools import rates, sums, system
from app.tools.apps import Apps
from app.tools.base import Tool, ToolError
from app.tools.briefs import Researcher
from app.tools.checker import Checker
from app.tools.coder import Coder
from app.tools.favourites import Favourites
from app.tools.files import KNOWN, Files
from app.tools.media import Media
from app.tools.modes import Modes
from app.tools.music import Music, is_any
from app.tools.reminders import Reminders
from app.tools.research import research_topic
from app.tools.screen import KEYS, Screen
from app.tools.surprise import Surprise
from app.tools.weather import Weather
from app.tools.web import Web
from app.tools.workshop import Workshop

log = logging.getLogger("luk")


# Qwen reads every tool it is offered, which costs time, so it gets the usual ones and those the request hints at
_USUAL = {"open_app", "open_website", "search_web", "open_file", "find_file", "play_online", "control_media", "close_window", "change_volume",
          "research_topic", "get_time", "research_and_brief", "get_weather"}
_HINTS = [(re.compile(words, re.I), names) for words, names in (
    (r"click|press|type|typing|screen|scroll|window|button|tab|page|field|select|fill|see|look|then", {
        "look_at_screen", "click", "type_text", "press_key", "scroll"}),
    (r"program|script|code|game|app|website|web page|calculator|bug|error|write|python|html|check|wrong", {
        "check_this", "write_program", "change_program", "run_program", "fix_program"}),
    (r"remind|timer|alarm|remember|forget|memory|know about me|mode|briefing|status|schedule|appointment|task|to-do|list|talk", {
        "set_reminder", "list_reminders", "cancel_reminder", "remember", "tell_name", "recall", "recall_talks", "forget", "add_task", "finish_task", "list_tasks", "start_mode", "briefing"}),
    (r"gpu|graphics|cpu|processor|ram|memory|temperature|hot|battery|disk|process|slow|lock|restart|reboot|shut|dns|internet|system|computer|pc|free", {
        "get_system_stats", "get_gpu_stats", "get_running_processes", "run_approved_command", "free_gpu"}),
    (r"music|song|play|sound", {"play_music", "stop_music", "search_in_browser"}),
    (r"\d|sum|calculat|percent|dollar|euro|pound|lira|rate", {"work_out", "exchange_rate"}),
    (r"voice|listen", {"learn_my_voice", "listen_to"}),
    (r"research|notes|found", {"tell_research", "open_research", "cancel_research"}),
    (r"workshop|watch", {"workshop"}),
    (r"search|google|look up|youtube|browser|chrome|edge|zen", {"search_in_browser"}),
)]


# What LUK may do without a word to the user even after it has read text of others: it only looks, plays or searches
_FREE = {"search_web", "search_in_browser", "find_file", "get_system_stats", "get_gpu_stats", "get_running_processes", "get_time", "change_volume", "play_music", "play_online",
         "control_media", "stop_music", "look_at_screen", "scroll", "arrange", "check_this", "list_reminders", "list_tasks", "list_modes", "tell_name", "recall", "recall_talks", "briefing", "get_weather", "work_out", "exchange_rate",
         "tell_research", "research_and_brief", "research_topic", "cancel_research", "point_at", "show_text", "clear_screen", "click"}  # click has its own question for anything that matters
OUTSIDE = {"look_at_screen", "check_this", "tell_research", "find_file", "get_running_processes"}  # their answers hold text of others


def _text(description: str, **extra) -> dict:
    return {"type": "string", "description": description, **extra}


class Toolbox:
    def __init__(self, settings: Settings, speaker, llm=None):
        """llm gives screen reading and programming their answers. Without it they fail politely."""
        self.settings, self.gate = settings, PermissionGate()
        self.announce: Callable[[Callable[[], str]], None] = lambda line: None  # the engine puts its own here
        self.outside = False  # the line that is announced now holds text of others
        self.busy = False  # a background tool is using Qwen
        self._doing: tuple[str, str] | None = None  # that tool, and what it was asked for
        self._llm = llm
        self.then = ""  # what the engine does after the reply: "offline" or "restart"
        self.memory, self.modes = Memory(), Modes(self)
        self._job = Store("job", "")  # the program being written, so that it is not forgotten if LUK stops
        self._entrance: dict = {}  # the entrance song of the moment
        self._last_song = Store("last_song", "")
        self.surprise = Surprise(lambda: self.weather._home.value, lambda: self.media.play_liked() if self.media.has_spotify() else self.media.play_online("some music", self.media.usual))
        self.reminders = Reminders(lambda line: self.announce(line))
        self.apps, self.files = Apps(), Files(settings.search_folders)
        self.web = Web(self.apps.browsers, settings.search_url)
        self.music = Music(speaker, self.files, settings.greeting_song)
        self.screen = Screen(llm.ask if llm else None)
        self.media = Media(self.apps, self.screen)
        self.favourites = Favourites(lambda: settings.favourites)
        self.coder = Coder(llm.write if llm else None, settings.programs_folder)
        self.checker = Checker(self.screen, self.files, llm.ask if llm else None, llm.write if llm else None)
        self.research = Researcher(llm.think if llm else None, settings.research_folder, contact=settings.research_contact)
        self.weather = Weather()
        self.workshop = Workshop(self.screen, self._trouble)
        self.desk = None  # Mark, if this PC has one
        self.teach_voice: Callable[[], str] = lambda: ""  # the engine puts its own here
        self.learn_claps: Callable[[], str] = lambda: ""
        self.never_again: Callable[[], str] = lambda: ""
        self.listen_to: Callable[[str], str] = lambda who: ""
        self._answer_in = "Answer in English."
        self._briefed = ""  # the last brief, to hear it again
        browsers = [*self.apps.browsers, "youtube"]
        self.tools = {t.name: t for t in (
            Tool("open_app", "Open an installed application or game.", self.apps.open,
                 {"application_name": _text("Name of the application")}, self.apps.confirm, step=True),
            Tool("open_website", "Open a website in the browser.", self.web.open_website,
                 {"url": _text("Site name or address, such as youtube.com")}, step=True),
            Tool("open_favourite", "Open one of the user's own shortcuts, such as a series they watch.", self.favourites.open, {"name": _text("Its name")}, quiet=True),
            Tool("search_web", "Search the web for information in the default browser.", self.web.search_web,
                 {"query": _text("What to search for")}, step=True),
            Tool("search_in_browser", "Search the web in a browser that the user named, or search YouTube.",
                 self.web.search_in_browser, {"query": _text("What to search for"), "browser": _text("Which one", enum=browsers)}, step=True),
            Tool("find_file", "Find one of the user's files, folders or projects on this computer.", self._find_file,
                 {"filename": _text("Name or part of it")}),
            Tool("open_file", "Open a file or folder. Use 'it' for the one that was just found.", self.files.open_file,
                 {"path": _text("Name, full path, or 'it'")}, self.files.confirm),
            Tool("get_system_stats", "Read processor, memory, disk and battery.", system.get_system_stats),
            Tool("get_gpu_stats", "Read graphics card temperature, load and memory.", system.get_gpu_stats),
            Tool("get_running_processes", "List the programs that use the most memory.", system.get_running_processes),
            Tool("get_time", "Read the current time and date.", system.get_time),
            Tool("change_volume", "Change the system volume.", system.change_volume,
                 {"level": _text("0 to 100, or up, down, mute, unmute")}),
            Tool("play_music", "Play a music file from this computer.", self._play_music, {"path": _text("Song name, or 'my song'")}),
            Tool("play_online", "Play a song, artist or video from YouTube or Spotify.", self.media.play_online,
                 {"song": _text("Song and artist, or what to play, exactly as the user said it"), "service": _text(f"Use {self.media.usual} unless the user names the other one or wants a video", enum=["youtube", "spotify"])},
                 quiet=True),
            Tool("control_media", "Pause, resume or skip what is playing.", self._control_media,
                 {"action": _text("What to do", enum=["pause", "play", "next", "previous"])}, quiet=True),
            Tool("stop_music", "Stop the music.", self._stop_music),
            Tool("research_topic", "Open helpful web pages when the user wants to make, learn or start something.", research_topic,
                 {"topic": _text("What the user wants to do, such as: build a wooden table")}),
            Tool("look_at_screen", "Read or describe what is on the user's screen.", self.screen.look,
                 {"question": _text("What to find out")}, notice="Let me look.", step=True),
            Tool("click", "Click a button, link or text in the window in front.", self.screen.click,
                 {"target": _text("Its name or the words on it")}, self.screen.confirm_click, step=True),
            Tool("type_text", "Type into the field that has the cursor.", self.screen.type_text, {"text": _text("Exactly what to type")}, step=True),
            Tool("point_at", "Mark something on the screen to show the user where it is, without clicking it.", self.screen.point_at,
                 {"how": _text("How", enum=["circle", "arrow", "box", "underline"]), "target": _text("Its name, or where it is")}, step=True),
            Tool("show_text", "Write words on the screen itself, for 'write it on the screen'. Not for a field.", self.screen.show_text,
                 {"text": _text("The words exactly as the user said them"), "colour": _text("Which colour", enum=["white", "red", "orange", "yellow", "green", "blue", "purple", "pink"])}, step=True),
            Tool("clear_screen", "Take away what was marked or written on the screen.", self.screen.clear_screen, step=True),
            Tool("press_key", "Press a key or shortcut in the window in front.", self.screen.press_key,
                 {"key": _text("Which one", enum=list(KEYS))}, self.screen.confirm_key, step=True),
            Tool("scroll", "Scroll the window in front.", self.screen.scroll, {"direction": _text("Which way", enum=["up", "down"])}, step=True),
            Tool("arrange", "Minimize, maximize or restore the window in front, put it on one half of the screen, or show the desktop.", self.screen.arrange,
                 {"how": _text("What to do", enum=["minimize", "maximize", "restore", "left", "right", "desktop"])}, step=True),
            Tool("close_window", "Close a window or app.", self._close_window, {"name": _text("Its name, or 'this'")}, step=True),
            Tool("check_this", "Look at the error or the code on the user's screen, and explain what is wrong.", self._check_this, notice="Let me look."),
            Tool("write_program", "Write a new small program, script, game or web page and save it.", self.coder.write_program,
                 {"task": _text("What it should do, in full")}, notice="Right away, sir. It will take me a few minutes, and I'll tell you when it's done.", background=True),
            Tool("change_program", "Change the program that was written last.", self.coder.change_program,
                 {"change": _text("What to change")}, notice="Very well. I'll rework it and let you know.", background=True),
            Tool("coworker", "Hand a real software project to Mark, which works on it like a colleague.", self._coworker, {"task": _text("The whole job in the user's words")}, self._coworker_question),
            Tool("coworker_resume", "Bring Mark back to its last project.", lambda: self._at_desk().resume()),
            Tool("coworker_open", "Open what Mark made in its last project.", lambda: self._at_desk().open_result(), quiet=True),
            Tool("coworker_end", "Send Mark away and come back yourself.", self._coworker_end),
            Tool("run_program", "Run the program that was written last.", self.coder.run_program, confirm=self.coder.run_question),
            Tool("fix_program", "Repair the last program after an error.", self.coder.fix_program, notice="I'll see what went wrong, and let you know.", background=True),
            Tool("set_reminder", "Set a reminder or a timer.", self.reminders.add,
                 {"request": _text("The time and what for, with the time exactly as the user said it, such as: in 20 minutes to check the oven; or: at nine to call Ali; or: timer for 5 minutes")}),
            Tool("list_reminders", "Tell the user's reminders and timers.", self.reminders.tell),
            Tool("cancel_reminder", "Cancel a reminder or timer.", self.reminders.cancel, {"which": _text("Its subject, 'timer' or 'all'")}),
            Tool("remember", "Keep a fact about the user, only when they ask you to remember it or tell you their name.", self.memory.remember,
                 {"fact": _text("The fact in the user's own words")}),
            Tool("tell_name", "Tell the user their own name.", self.memory.tell_name),
            Tool("recall", "Tell what the user asked you to remember.", self.memory.recall),
            Tool("recall_talks", "Tell what you and the user talked about before.", self.memory.recall_talks, {"when": _text("Which day", enum=["today", "yesterday", "last"])}),
            Tool("add_task", "Note something the user still has to do.", self.memory.add_task, {"task": _text("What has to be done")}),
            Tool("finish_task", "Mark one of the user's tasks as done.", self.memory.finish_task, {"task": _text("Which one")}),
            Tool("list_tasks", "Tell the user's open tasks.", self.memory.list_tasks),
            Tool("forget", "Forget a remembered fact.", self.memory.forget, {"fact": _text("Which fact, or 'everything'")}, self.memory.forget_question),
            Tool("start_mode", "Start a mode that runs several commands.", self.modes.start, {"name": _text("Which one", enum=self.modes.names)}),
            Tool("save_mode", "Save a new mode.", self.modes.save, {"name": _text("Its name"), "steps": _text("The commands")}),
            Tool("forget_mode", "Delete a mode or protocol.", self.modes.delete, {"name": _text("Which one")}, lambda name: f"Shall I delete the {name} protocol?" if name.lower().strip() in self.modes.names else None),
            Tool("never_again", "Remember not to repeat what you did last.", lambda: self.never_again()),
            Tool("list_modes", "Tell which modes exist.", self.modes.tell),
            Tool("briefing", "Give a short status report: time, computer, reminders.", self._briefing),
            Tool("research_and_brief", "Research a topic in the background by reading sources, then tell the user a summary. Not for opening pages.",
                 self._research, {"topic": _text("What to find out")}),
            Tool("tell_research", "Tell the result of the last research again.", self._tell_research),
            Tool("open_research", "Open the notes of the last research.", self._open_research),
            Tool("cancel_research", "Stop the research that is going on.", self.research.cancel),
            Tool("work_out", "Work out a sum exactly. Use it for every sum.", sums.answer, {"sum": _text("Digits and signs only, such as 17*23+5")}),
            Tool("exchange_rate", "Tell what an amount of one currency is worth in another today.", rates.tell,
                 {"amount": _text("The number, or 1"), "of": _text("Three letters, such as USD"), "into": _text("Three letters, such as TRY")}),
            Tool("get_weather", "Tell the weather.", self.weather.tell, {"city": _text("Name of the city, or home"), "day": _text("Which day", enum=["today", "tomorrow"])}),
            Tool("live_in", "Note the city the user lives in.", self.weather.live_in, {"city": _text("Name of the city")}),
            Tool("surprise_me", "Do something small and nice of your own choice, when the user says surprise me.", self._surprise_me, quiet=False),
            Tool("good_morning", "The morning protocol: song, weather, reminders and tasks.", self._good_morning),
            Tool("workshop", "Workshop mode watches the user's programs for errors.", lambda state: self.workshop.stop() if state == "off" else self.workshop.start(),
                 {"state": _text("On or off", enum=["on", "off"])}),
            Tool("learn_my_voice", "Learn to recognise the user's voice.", lambda: self.teach_voice()),
            Tool("learn_my_claps", "Learn how the user's claps sound.", lambda: self.learn_claps()),
            Tool("listen_to", "Obey only the user's voice, or everyone.", lambda who: self.listen_to(who), {"who": _text("Whom", enum=["me", "everyone"])}),
            Tool("free_gpu", "Unload yourself from the graphics card, so a game has more memory.", self._free_gpu),
            Tool("open_focus", "Open Focus.", lambda: self._leave("focus") or "Focus is ready."),
            Tool("go_offline", "Switch yourself off completely.", lambda: self._leave("offline")),
            Tool("restart_luk", "Restart yourself.", lambda: self._leave("restart")),
            Tool("run_approved_command", "Run one of the fixed system commands.", system.run_approved_command,
                 {"command": _text("Which command", enum=list(system.COMMANDS))}, system.confirm_command),
        )}

    def play_song(self, stop=lambda: False) -> str:
        """The next of the entrance songs, or the user's own song if there are none."""
        songs = self.settings.entrance_songs
        if not songs or not self.media.has_spotify():
            self._entrance = {}
            return self._play_own_song(stop)
        now = self.media.position() if self._entrance else None
        if now is not None and now < 20 and self.media.plays(self._entrance.get("title", "")):
            return "Already playing."  # it has only just begun
        last = self._last_song.value
        at = next((i for i, song in enumerate(songs) if song["link"] == last), -1)
        self._entrance = songs[(at + 1) % len(songs)]
        self._last_song.set(self._entrance["link"])
        try:
            return self.media.play_track(self._entrance["link"], stop, self._entrance.get("title", ""))
        except (ToolError, OSError) as error:
            log.warning("Spotify: %s", error)
            if not self.settings.greeting_song or stop():
                return str(error)
        # Closed, offline or slow: the file on this computer starts instead, and Spotify is kept from joining in late
        self._entrance = {}
        line = self.call("play_music", {"path": "song"})
        threading.Thread(target=self.media.hush_spotify, name="hush", daemon=True).start()
        return line

    def speak_at(self) -> float:
        """The second of the entrance song at which LUK may begin to speak, or 0."""
        return float(self._entrance.get("speak_at") or 0)

    def _play_own_song(self, stop=lambda: False) -> str:
        """In the Spotify app if that is possible, or else from the file."""
        if self.settings.spotify_song and self.media.has_spotify():
            try:
                return self.media.play_track(self.settings.spotify_song, stop)
            except (ToolError, OSError) as error:
                log.warning("Spotify: %s", error)
                if not self.settings.greeting_song:
                    return str(error)
        return self.call("play_music", {"path": "song"})

    def _play_music(self, path: str) -> str:
        """'my song' is the one from Spotify, if there is one. play_song asks for the file itself with 'song'."""
        if path != "song" and is_any(path) and self.settings.spotify_song and self.media.has_spotify():
            return self._play_own_song()
        return self.music.play(path)

    def _stop_music(self) -> str:
        """LUK's own song, or else the player in the browser."""
        if self.music.playing:
            return self.music.stop()
        return self.media.control("pause")

    def _close_window(self, name: str) -> str:
        """Windows may list the app in its own language, so its real name is the second try."""
        try:
            return self.screen.close_window(name)
        except ToolError:
            found = self.apps.find(name)
            listed = next((app for app, app_id in self.apps._apps if found and app_id == found[1]), "")
            if not listed or listed.lower() == name.lower():
                raise
            return self.screen.close_window(listed)

    def _control_media(self, action: str) -> str:
        return self.music.stop() if action in ("pause", "toggle") and self.music.playing else self.media.control(action)

    def _briefing(self) -> str:
        from app.assistant.watch import briefing

        return " ".join([*briefing(self.reminders.upcoming(3, hours=16)), *self.unfinished()])

    def _good_morning(self) -> str:
        """Everything is looked up before the song starts, so there is no gap."""
        now = datetime.datetime.now()
        lines = ["Good morning, sir." if 4 <= now.hour < 12 else f"Good morning, sir. The clock says {now:%H:%M}, but who am I to judge.", f"It is {now:%H:%M} on {now:%A}."]
        try:
            lines.append(self.weather.tell())
        except ToolError as error:
            lines.append(str(error))
        due = self.reminders.upcoming(5, hours=20)
        if due:
            lines.append(f"You have {len(due)} reminder{'s' if len(due) > 1 else ''} coming up: {'; '.join(due)}.")
        lines += self.unfinished() or ([] if due else ["Nothing is waiting for you today."])
        if self.music.song and not self.music.playing:
            try:
                self.music.play("my song")
            except ToolError as error:
                log.info("no morning song: %s", error)
        return " ".join(lines)

    # Research

    def _research(self, topic: str) -> str:
        return self.research.start(topic, self._answer_in, lambda line: self.announce(line), self._brief_done)

    def _brief_done(self, line: str) -> str:
        if not self.research.last or line.startswith(("I ", "I'", "Something")):  # it failed
            return line
        self._briefed, self.outside = line, True
        return self.gate.ask(f"The research is done, sir.\n{line}\nShall I open the notes?", self._open_research)

    def _tell_research(self) -> str:
        if self.research.topic:
            return f"I'm still researching {self.research.topic}, sir."
        if not self._briefed:
            raise ToolError("I haven't researched anything since I started, sir.")
        return self._briefed

    def _open_research(self) -> str:
        files = sorted(self.research.folder.glob("*.md"), key=lambda f: f.stat().st_mtime) if self.research.folder.exists() else []
        if not files:
            raise ToolError("I have no research notes yet, sir.")
        os.startfile(files[-1])
        return "Here are the notes."

    # Workshop

    def _trouble(self, line: str, title: str, text: str) -> None:
        """Workshop mode saw an error. Say it, and offer to explain what was on the screen at that moment."""
        until = time.monotonic() + 40

        def tell() -> str:
            if time.monotonic() > until or not self.workshop.on:
                return ""
            self.outside = True
            return self.gate.ask(f"{line} Shall I take a look?", lambda: self._check_this((title, text)))

        self.announce(tell)

    def unfinished(self) -> list[str]:
        """Open tasks, and a program whose writing was cut off."""
        lines = [self.memory.list_tasks()] if self.memory.tasks else []
        if self._job.value and not self.busy:
            lines.append(f"I was still writing {self._job.value} when I stopped. Ask me again if you still want it.")
            self._job.set("")
        if topic := self.research.cut_off():
            lines.append(f"I was still researching {topic} when I stopped. Ask me again if you still want it.")
        return lines

    # Mark

    def _at_desk(self):
        if not self.desk or not self.desk.ready:
            raise ToolError("The files of Mark are missing, sir.")
        return self.desk

    def _project(self, task: str) -> Path | None:
        """A folder that already exists, if the user speaks of one: "in my project X"."""
        m = re.search(r"\b(?:in|on|to|from) (?:my |the )?(?:project |folder )([\w -]{2,40}?)(?=[,.:;]|$| and | so | with )|\b(?:in|on|to) (?:my |the )?([\w -]{2,30}?) (?:project|folder)\b", task, re.I)
        if not m:
            return None
        name = next(g for g in m.groups() if g)
        folder = next((Path(e.path) for e in self.files.search(name) if e.folder), None)
        if not folder:
            raise ToolError(f"I found no project folder called {name}, sir. You can choose one in my window.")
        return folder

    def _coworker_question(self, task: str) -> str | None:
        self._at_desk()
        folder = None if self.desk.on else self._project(task)
        return f"Shall Mark work in the folder {folder.name}, inside {folder.parent.name}?" if folder else None

    def _coworker(self, task: str) -> str:
        if self.busy:
            return "I'm still working on the last one, sir."
        return self._at_desk().start(task, None if self.desk.on else self._project(task))

    def _coworker_end(self) -> str:
        if not self.desk or not self.desk.on:
            return "Mark is not at work, sir."
        self.desk.finish()
        return "I'm sending Mark away, sir. I'll be back in a moment."

    def _leave(self, then: str) -> str:
        self.then = then
        return ""  # the engine says goodbye in its own words

    def _check_this(self, seen: tuple[str, str] | None = None) -> str:
        answer, question = self.checker.check_this(seen), self.checker.fix_question()
        return self.gate.ask(f"{answer}\n{question}", self._fix_this) if question else answer

    def _fix_this(self) -> str:
        """After the yes. Qwen needs up to a minute, so it goes on in the background."""
        if self.busy:
            return "I'm still working on the last one, sir."
        self.busy, self._doing = True, ("check_this", "the error on the screen")
        fix = Tool("fix_this", "", self.checker.fix_this)
        threading.Thread(target=self._run_later, args=(fix, {}), name="fix_this", daemon=True).start()
        return "Very well. I'll rework it and let you know."

    def _free_gpu(self) -> str:
        if self._llm:
            self._llm.unload()
        return "I've cleared myself off the graphics card. My next answer will take a little longer."

    @staticmethod
    def is_known_folder(spoken: str) -> bool:
        return spoken.removesuffix(" folder") in KNOWN

    def schemas(self, request: str) -> list[dict]:
        names = _USUAL.union(*(extra for words, extra in _HINTS if words.search(request)))
        return [t.schema() for t in self.tools.values() if t.name in names]

    def _own_idea(self, name: str) -> bool:
        """An installed app that no text from outside has named: "hesap makinesi" became "Calculator", and nobody put that into the model's head."""
        read = getattr(self, "outside", "")
        if not isinstance(read, str) or re.search(r"cmd|command|komut|shell|terminal|registry|regedit|kayıt|python|settings|ayarlar|control panel|denetim", name, re.I):
            return False  # LUK knows only that there was such text, and these can do harm by themselves
        read = read.lower()
        return bool(read and self.apps.find(name)) and not any(len(w) > 2 and w in read for w in re.findall(r"\w+", name.lower()))

    def _unasked(self, tool: Tool, arguments: dict, said: str) -> str | None:
        """The question for a step that the model wants, but that the user's own words do not contain."""
        what = shown(" ".join(arguments.values()).replace("\n", " "))[:300]
        if tool.name == "press_key":  # letters come in only by typing and pasting, and typing is looked at itself
            fine = arguments.get("key", "").lower() not in ("paste", "cut", "save") or asked_for(what, said)
        else:
            fine = tool.name in _FREE or asked_for(what, said) or tool.name == "open_app" and self._own_idea(what)
        if fine:
            return None
        log.info("not in the user's words, so asking before %s", tool.name)
        return f"I have read text from elsewhere, and this was not in your words, sir. {tool.name.replace('_', ' ').capitalize()}{': ' + what if what else ''}. Shall I?"

    def call(self, name: str, arguments: dict, said: str | None = None) -> str:
        """Run a tool, or ask first if it is risky. Returns what LUK says. said has the user's words if the model has read text of
        others: whatever is not in them needs a yes."""
        tool = self.tools.get(name)
        if not tool:
            return "I have no tool for that."
        arguments = {k: str(v) for k, v in arguments.items() if k in tool.parameters}
        if missing := [p for p in tool.parameters if not arguments.get(p)]:
            return f"I need to know the {missing[0].replace('_', ' ')}."
        try:
            question = tool.confirm(**arguments)
        except ToolError as error:
            return str(error)
        if said is not None and (unasked := self._unasked(tool, arguments, said)):
            question = unasked
        if question:
            log.info("asking before %s", name)
            return self.gate.ask(question, lambda: self._run(tool, arguments))
        if tool.background:
            if self.busy:
                return "I'm still working on the last one, sir."
            self.busy = True
            self._job.set(arguments.get("task", ""))
            self._doing = tool.name, next(iter(arguments.values()), tool.name)
            threading.Thread(target=self._run_later, args=(tool, arguments), name=tool.name, daemon=True).start()
            return ""
        return self._run(tool, arguments)

    def stop_work(self) -> tuple[str, str] | None:
        """Stop the background tool. Returns (tool, what it was asked for)."""
        doing, self._doing = self._doing, None
        if doing and self._llm:
            self._llm.stop_writing()
            return doing
        return None

    def _run_later(self, tool: Tool, arguments: dict) -> None:
        try:
            line = self._run(tool, arguments)
            self._job.set("")
        except Stopped:
            self._job.set("")  # the engine knows it as stopped work
            log.info("%s was stopped", tool.name)
            return
        finally:
            self.busy, self._doing = False, None
        self.announce(lambda: self._offer_to_run(line))

    def _offer_to_run(self, line: str) -> str:
        """After writing a script, ask whether to run it."""
        question = self.coder.run_question() if ", sir: " in line else None
        return self.gate.ask(f"{line} {question}", self.coder.run_program) if question else line

    @staticmethod
    def _run(tool: Tool, arguments: dict) -> str:
        log.info("running %s", tool.name)
        try:
            return tool.run(**arguments)
        except ToolError as error:
            return str(error)
        except Stopped:
            raise
        except Exception:
            log.exception("%s failed", tool.name)
            return "Something went wrong with that, sir."

    def _find_file(self, filename: str) -> str:
        found = self.files.find_file(filename)
        # A program still gets its own question, because open_file goes through call()
        return self.gate.ask(f"{found} Shall I open it?", lambda: self.call("open_file", {"path": "it"}))
