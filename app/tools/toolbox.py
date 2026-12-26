"""All tools in one place, and the only way to run one."""
import datetime
import logging
import os
import re
import threading
import time
from collections.abc import Callable

from app.configuration.settings import Settings
from app.memory.memory import Memory
from app.memory.store import Store
from app.security.permissions import PermissionGate
from app.tools import system
from app.tools.apps import Apps
from app.tools.base import Tool, ToolError
from app.tools.briefs import Researcher
from app.tools.checker import Checker
from app.tools.coder import Coder
from app.tools.files import KNOWN, Files
from app.tools.media import Media
from app.tools.modes import Modes
from app.tools.music import Music
from app.tools.reminders import Reminders
from app.tools.research import research_topic
from app.tools.screen import KEYS, Screen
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
        "set_reminder", "list_reminders", "cancel_reminder", "remember", "recall", "recall_talks", "forget", "add_task", "finish_task", "list_tasks", "start_mode", "briefing"}),
    (r"gpu|graphics|cpu|processor|ram|memory|temperature|hot|battery|disk|process|slow|lock|restart|reboot|shut|dns|internet|system|computer|pc|free", {
        "get_system_stats", "get_gpu_stats", "get_running_processes", "run_approved_command", "free_gpu"}),
    (r"music|song|play|sound", {"play_music", "stop_music", "search_in_browser"}),
    (r"voice|listen", {"learn_my_voice", "listen_to"}),
    (r"research|notes|found", {"tell_research", "open_research", "cancel_research"}),
    (r"workshop|watch", {"workshop"}),
    (r"search|google|look up|youtube|browser|chrome|edge|zen", {"search_in_browser"}),
)]


def _text(description: str, **extra) -> dict:
    return {"type": "string", "description": description, **extra}


class Toolbox:
    def __init__(self, settings: Settings, speaker, llm=None):
        """llm gives screen reading and programming their answers. Without it they fail politely."""
        self.gate = PermissionGate()
        self.announce: Callable[[Callable[[], str]], None] = lambda line: None  # the engine puts its own here
        self.busy = False  # a background tool is using Qwen
        self._llm = llm
        self.then = ""  # what the engine does after the reply: "offline" or "restart"
        self.memory, self.modes = Memory(), Modes(self)
        self._job = Store("job", "")  # the program being written, so that it is not forgotten if LUK stops
        self.reminders = Reminders(lambda line: self.announce(line))
        self.apps, self.files = Apps(), Files(settings.search_folders)
        self.web = Web(self.apps.browsers, settings.search_url)
        self.music = Music(speaker, self.files, settings.greeting_song)
        self.screen = Screen(llm.ask if llm else None)
        self.media = Media(self.apps, self.screen)
        self.coder = Coder(llm.write if llm else None, settings.programs_folder)
        self.checker = Checker(self.screen, self.files, llm.ask if llm else None, llm.write if llm else None)
        self.research = Researcher(llm.think if llm else None, settings.research_folder, contact=settings.research_contact)
        self.weather = Weather()
        self.workshop = Workshop(self.screen, self._trouble)
        self.teach_voice: Callable[[], str] = lambda: ""  # the engine puts its own here
        self.listen_to: Callable[[str], str] = lambda who: ""
        self._briefed = ""  # the last brief, to hear it again
        browsers = [*self.apps.browsers, "youtube"]
        self.tools = {t.name: t for t in (
            Tool("open_app", "Open an installed application or game.", self.apps.open,
                 {"application_name": _text("Name of the application")}, self.apps.confirm, step=True),
            Tool("open_website", "Open a website in the browser.", self.web.open_website,
                 {"url": _text("Site name or address, such as youtube.com")}, step=True),
            Tool("search_web", "Search the web for information in the default browser.", self.web.search_web,
                 {"query": _text("What to search for")}),
            Tool("search_in_browser", "Search the web in a browser that the user named, or search YouTube.",
                 self.web.search_in_browser, {"query": _text("What to search for"), "browser": _text("Which one", enum=browsers)}),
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
            Tool("play_music", "Play a music file from this computer.", self.music.play, {"path": _text("Song name, or 'my song'")}),
            Tool("play_online", "Play a song, artist or video from YouTube or Spotify.", self.media.play_online,
                 {"song": _text("Song and artist, or what to play"), "service": _text("Use youtube unless the user says spotify", enum=["youtube", "spotify"])},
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
            Tool("press_key", "Press a key or shortcut in the window in front.", self.screen.press_key,
                 {"key": _text("Which one", enum=list(KEYS))}, self.screen.confirm_key, step=True),
            Tool("scroll", "Scroll the window in front.", self.screen.scroll, {"direction": _text("Which way", enum=["up", "down"])}, step=True),
            Tool("close_window", "Close a window or app.", self.screen.close_window, {"name": _text("Its name, or 'this'")}, step=True),
            Tool("check_this", "Look at the error or the code on the user's screen, and explain what is wrong.", self._check_this, notice="Let me look."),
            Tool("write_program", "Write a new small program, script, game or web page and save it.", self.coder.write_program,
                 {"task": _text("What it should do, in full")}, notice="Right away, sir. It will take me a few minutes, and I'll tell you when it's done.", background=True),
            Tool("change_program", "Change the program that was written last.", self.coder.change_program,
                 {"change": _text("What to change")}, notice="Very well. I'll rework it and let you know.", background=True),
            Tool("run_program", "Run the program that was written last.", self.coder.run_program, confirm=self.coder.run_question),
            Tool("fix_program", "Repair the last program after an error.", self.coder.fix_program, notice="I'll see what went wrong, and let you know.", background=True),
            Tool("set_reminder", "Set a reminder or a timer.", self.reminders.add,
                 {"request": _text("The time and what for, such as: in 20 minutes to check the oven; or: timer for 5 minutes")}),
            Tool("list_reminders", "Tell the user's reminders and timers.", self.reminders.tell),
            Tool("cancel_reminder", "Cancel a reminder or timer.", self.reminders.cancel, {"which": _text("Its subject, 'timer' or 'all'")}),
            Tool("remember", "Keep a fact about the user, only when they ask you to remember it or tell you their name.", self.memory.remember,
                 {"fact": _text("The fact in the user's own words")}),
            Tool("recall", "Tell what the user asked you to remember.", self.memory.recall),
            Tool("recall_talks", "Tell what you and the user talked about before.", self.memory.recall_talks, {"when": _text("Which day", enum=["today", "yesterday", "last"])}),
            Tool("add_task", "Note something the user still has to do.", self.memory.add_task, {"task": _text("What has to be done")}),
            Tool("finish_task", "Mark one of the user's tasks as done.", self.memory.finish_task, {"task": _text("Which one")}),
            Tool("list_tasks", "Tell the user's open tasks.", self.memory.list_tasks),
            Tool("forget", "Forget a remembered fact.", self.memory.forget, {"fact": _text("Which fact, or 'everything'")}, self.memory.forget_question),
            Tool("start_mode", "Start a mode that runs several commands.", self.modes.start, {"name": _text("Which one", enum=self.modes.names)}),
            Tool("save_mode", "Save a new mode.", self.modes.save, {"name": _text("Its name"), "steps": _text("The commands")}),
            Tool("list_modes", "Tell which modes exist.", self.modes.tell),
            Tool("briefing", "Give a short status report: time, computer, reminders.", self._briefing),
            Tool("research_and_brief", "Research a topic in the background by reading sources, then tell the user a summary. Not for opening pages.",
                 self._research, {"topic": _text("What to find out")}),
            Tool("tell_research", "Tell the result of the last research again.", self._tell_research),
            Tool("open_research", "Open the notes of the last research.", self._open_research),
            Tool("cancel_research", "Stop the research that is going on.", self.research.cancel),
            Tool("get_weather", "Tell the weather.", self.weather.tell, {"city": _text("Name of the city, or home"), "day": _text("Which day", enum=["today", "tomorrow"])}),
            Tool("live_in", "Note the city the user lives in.", self.weather.live_in, {"city": _text("Name of the city")}),
            Tool("good_morning", "The morning protocol: song, weather, reminders and tasks.", self._good_morning),
            Tool("workshop", "Workshop mode watches the user's programs for errors.", lambda state: self.workshop.stop() if state == "off" else self.workshop.start(),
                 {"state": _text("On or off", enum=["on", "off"])}),
            Tool("learn_my_voice", "Learn to recognise the user's voice.", lambda: self.teach_voice()),
            Tool("listen_to", "Obey only the user's voice, or everyone.", lambda who: self.listen_to(who), {"who": _text("Whom", enum=["me", "everyone"])}),
            Tool("free_gpu", "Unload yourself from the graphics card, so a game has more memory.", self._free_gpu),
            Tool("go_offline", "Switch yourself off completely.", lambda: self._leave("offline")),
            Tool("restart_luk", "Restart yourself.", lambda: self._leave("restart")),
            Tool("run_approved_command", "Run one of the fixed system commands.", system.run_approved_command,
                 {"command": _text("Which command", enum=list(system.COMMANDS))}, system.confirm_command),
        )}

    def _stop_music(self) -> str:
        """LUK's own song, or else the player in the browser."""
        if self.music.playing:
            return self.music.stop()
        return self.media.control("pause")

    def _control_media(self, action: str) -> str:
        return self.music.stop() if action == "pause" and self.music.playing else self.media.control(action)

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
        return self.research.start(topic, "Answer in English.", lambda line: self.announce(line), self._brief_done)

    def _brief_done(self, line: str) -> str:
        if not self.research.last or line.startswith(("I ", "I'", "Something")):  # it failed
            return line
        self._briefed = line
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
        self.busy = True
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

    def call(self, name: str, arguments: dict) -> str:
        """Run a tool, or ask first if it is risky. Returns what LUK says."""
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
        if question:
            log.info("asking before %s", name)
            return self.gate.ask(question, lambda: self._run(tool, arguments))
        if tool.background:
            if self.busy:
                return "I'm still working on the last one, sir."
            self.busy = True
            self._job.set(arguments.get("task", ""))
            threading.Thread(target=self._run_later, args=(tool, arguments), name=tool.name, daemon=True).start()
            return ""
        return self._run(tool, arguments)

    def _run_later(self, tool: Tool, arguments: dict) -> None:
        try:
            line = self._run(tool, arguments)
            self._job.set("")
        finally:
            self.busy = False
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
        except Exception:
            log.exception("%s failed", tool.name)
            return "Something went wrong with that, sir."

    def _find_file(self, filename: str) -> str:
        found = self.files.find_file(filename)
        # A program still gets its own question, because open_file goes through call()
        return self.gate.ask(f"{found} Shall I open it?", lambda: self.call("open_file", {"path": "it"}))
