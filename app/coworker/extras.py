"""What Mark has besides its hands: a plan that needs a yes, goals, going back, notes on a project, the internet, hooks and tools of other programs.

These are parts of the desk, in a file of their own. commands.py turns what the user types with a slash into calls of them."""
import json
import logging
import re
import shutil
import time
from pathlib import Path

from app.coworker import commands, lookup
from app.coworker import files as given
from app.coworker.plugs import Plugs
from app.coworker.points import Points
from app.coworker.workspace import OWN, Refused, _cut
from app.memory.store import Store
from app.security.outside import Question, wrap

log = logging.getLogger("luk")

READS = {"list_files", "read_file", "search", "read_skill", "ask_user", "web_search", "read_page", "show_changes", "look_at_picture", "propose_plan"}  # these change nothing
RULES_FILES = ("MARK.md", "CLAUDE.md", "AGENTS.md")
GOAL_ROUNDS = 8
SQUEEZE = object()  # in the queue of the user's words: make the talk shorter

PLAN_FIRST = """(From LUK, not the user.) Plan mode is on. Change and run nothing yet. Look at the files that matter, then call propose_plan. The user reads the plan and says yes or no."""
GOAL = """(From LUK, not the user.) The user set this goal: {}
Do not trust your memory. Check with a tool whether it is fully reached now. If it is, answer with GOAL REACHED and in one sentence what proves it. If it is not, go on working. If only the user can solve what is in the way, answer with GOAL BLOCKED and say what you need."""
SUMMARY = """(From LUK, not the user.) The talk gets too long for your memory. Write notes for yourself, at most 350 words, without a tool: what the user wants and decided, in their words; which files there are and what each does; what works and how you know it; what is still to do; faults you met and what helped. Only what you know from above."""


class Extras:
    def _extras(self) -> None:
        self.plan_first = False  # each message begins with a plan that the user has to agree to
        self.plan_once = False  # and only the next one
        self.look_only = False  # this turn changes nothing
        self.goal = ""
        self.choices: list[str] = []  # answers that the user can press
        self.put_back = ""  # a message that was taken back and stands in the box again
        self.plugs = Plugs()
        self._notes = Store("mark_projects", {})  # {folder: {"facts": [...], "hooks": {...}}}
        self._plug_tools: list[dict] = []
        self._shown: dict[str, str] = {}  # what stands in the window in place of a long message
        self._spoken: dict[str, str] = {}  # what the user typed for it
        self._aimed: tuple[Path | None, bool] = (None, False)
        self._turning = False
        self._undone: list[str] = []  # files that the user took back since the last message
        self._clear()

    def _clear(self) -> None:
        """Another project, or a new talk."""
        self._agreed, self._nagged, self._failed_hooks = False, False, 0
        self._web, self._links, self._plug_ok = False, set(), set()

    # What the commands use

    @property
    def busy(self) -> bool:
        return self.on and (self.state != "waiting" or self._turning)

    def command(self, text: str, folder: Path | None = None, new: bool = False) -> bool:
        """False if it is not one, and then it is a message like any other."""
        self._aimed = (folder, new)
        name = text.strip().split()[0] if text.strip() else ""
        if self.busy and name in ("/review", "/rewind", "/compact", "/new"):
            self.info("busy")
            return True
        return commands.run(self, text)

    def info(self, key: str, *parts: object) -> None:
        self._line("info", "|".join([key, *map(commands.clean, parts)]))

    def tell_mark(self, text: str, shown: str = "") -> None:
        if shown:
            self._shown[text] = shown.strip()
        folder, new = self._aimed
        if self.on and not folder and not new:
            self.say(text)
        else:
            self.switch(text, folder if folder or new else self.place)

    def _as_shown(self, text: str) -> str:
        return self._shown.pop(text, text)

    def _over(self) -> None:
        """The turn has ended, and with it what counted only for that."""
        self._turning = self.look_only = False
        if self.plan_once:
            self.plan_first = self.plan_once = False

    def points(self) -> list[dict]:
        return self._points_of(self.place).all if self.place else []

    def _points_of(self, folder: Path) -> Points:
        return Points(self._job_of(folder).with_suffix(""), folder.resolve())

    def changes(self) -> str:
        return self._points_of(self.place).changes() if self.place else ""

    def _begin_point(self, said: str) -> None:
        """Called before the message of the user joins the talk."""
        lines = [list(line) for line in self.lines[-100:]]
        if lines and lines[-1][0] == "you":
            lines.pop()
        self.kept.begin(said.partition(given.BREAK)[0], {"messages": self._slim(), "plan": self.plan, "done": sorted(self.done), "lines": lines, "said": self._said[:-1][-40:]})

    def rewind(self, index: int) -> None:
        """Files and talk as they were before that message, which goes back into the box."""
        place = self.place
        kept = self.kept if self.on else self._points_of(place) if place else None
        if self.busy or not kept or not 0 <= index < len(kept.all):
            return self.info("no_points")
        talk, said = kept.talk(index), kept.all[index]["said"]
        count = self._restore(place.resolve(), kept, kept.before(index))
        kept.cut(index)
        self._messages, self.plan, self.done, self._said = talk["messages"], talk["plan"], set(talk["done"]), list(talk["said"])
        self.lines[:] = talk["lines"]
        self.folder = place
        if self._messages:
            self._save()
        else:
            self._job.unlink(missing_ok=True)
        self.put_back, self.goal, self._undone = said, "", []
        self.info("rewound", count)

    def _restore(self, root: Path, kept: Points, files: dict) -> int:
        """Give these files back what they held. What is in them now is laid aside, so it is never lost either. How many were changed."""
        aside, made, count = root / OWN / "before" / time.strftime("rewind_%Y-%m-%d_%H%M%S"), Store("mark_made", {}), 0
        own = dict(made.value.get(str(root), {}))
        for name, was in files.items():
            path = (root / name).resolve()
            if not path.is_relative_to(root):
                continue
            old = kept.content(was)
            now = path.read_bytes() if path.is_file() else None
            if now != old:
                count += 1
                if now is not None:
                    copy = aside / name
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, copy)
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(old)
            own.pop(name, None)
            if was and was[1]:
                own[name] = was[1]
        made.set({**made.value, str(root): own})
        return count

    def changed_files(self) -> list[tuple[str, str, str]]:
        """(name, "new", "changed" or "deleted", diff) of what Mark changed in this project."""
        return self._points_of(self.place).each() if self.place else []

    def undo_file(self, name: str) -> None:
        """One file as it was before Mark first changed it. The talk stays, and Mark hears of it with the next message."""
        place = self.place
        kept = self.kept if self.on else self._points_of(place) if place else None
        if self.busy:
            return self.info("busy")
        if not kept or name not in (files := kept.before()):
            return self.info("no_points")
        self._restore(place.resolve(), kept, {name: files[name]})
        self._undone.append(name)
        self.info("undone", name)

    def _told_undone(self, text: str) -> str:
        """The message, and for Mark which files the user took back since the last one."""
        names, self._undone = self._undone, []
        return f"{text}{given.NOTE}The user took these files back to how they were before your first change: {', '.join(names)}. Leave them so." if names else text

    # What the user gives

    def attach(self, text: str, paths: list[Path], folder: Path | None, new: bool = False) -> tuple[str, Path] | None:
        """Copy files into the project. (the message as Mark gets it, the project), or None if they cannot be taken. Without a folder it is a new project."""
        root = (None if new else folder or self.place) or self._new_folder(text or paths[0].stem)
        try:
            names = given.bring(paths, root)
        except given.TooMuch as error:
            self.info("too_much", error)
            return None
        except OSError as error:
            log.warning("attaching: %s", error)
            self.info("not_attached")
            return None
        if not names:
            self.info("not_attached")
            return None
        whole = (text or "Look at what I attached.") + given.note(names, root)
        self._shown[whole] = text + given.BREAK + ", ".join(n.rsplit("/", 1)[-1] for n in names)
        return whole, root

    def find_files(self, words: str, folder: Path | None = None) -> list[str]:
        root = folder or self.place
        return given.find(root, words) if root else []

    def talk_as_text(self) -> str:
        return given.as_text(self.lines, self.place.name if self.place else "Mark")

    def shorten_now(self) -> None:
        if self.on:
            self._turning = True  # nothing else may change the talk meanwhile
            self._words.put(SQUEEZE)
        else:
            self.info("later")

    def fresh(self, rest: str) -> None:
        """A clean talk in the same project."""
        if not (place := self.place):
            return self.info("no_project")
        self._job_of(place).unlink(missing_ok=True)
        self._messages, self.plan, self.done, self.goal = [], [], set(), ""
        self.lines.clear()
        self.info("new")
        if rest:
            self.tell_mark(rest)

    def _note(self, key: str, value=None):
        """Read or write something about the project that is open."""
        about = self._notes.value.get(str(self.place), {}) if self.place else {}
        if value is not None and self.place:
            self._notes.set({**self._notes.value, str(self.place): {**about, key: value}})
        return about.get(key)

    def facts(self) -> list[str]:
        return self._note("facts") or []

    def keep_fact(self, fact: str) -> bool:
        fact = " ".join(fact.split())[:300]
        if not self.place or not fact:
            return False
        self._note("facts", [*[f for f in self.facts() if f != fact], fact][-30:])
        return True

    def drop_fact(self, index: int) -> bool:
        facts = self.facts()
        if not 0 <= index < len(facts):
            return False
        self._note("facts", facts[:index] + facts[index + 1:])
        return True

    def take_rules(self) -> str:
        """The rules of the project that other programs use too, taken over because the user asked for it. The name of the file, or ''."""
        for name in RULES_FILES:
            if self.place and (self.place / name).is_file():
                self.set_project_rules((self.place / name).read_text(encoding="utf-8", errors="replace")[:6000])
                return name
        return ""

    def hooks(self) -> dict[str, str]:
        return self._note("hooks") or {}

    def set_hook(self, when: str, command: str) -> bool:
        self._note("hooks", {**self.hooks(), when: command})
        return bool(self.place)

    def room(self) -> tuple[int, int, int]:
        from app.coworker.desk import size  # the desk is built on this file

        used, whole = size(self._messages), self._settings.coworker_context
        return used, whole, round(100 * used / whole)

    # The talk

    def _squeeze(self, keep: int = 8) -> bool:
        """Mark sums up what is long ago, so that nothing important is lost when it leaves its memory."""
        from app.coworker.desk import shorten, size

        old, new = self._messages[2:-keep], self._messages[-keep:]
        while new and new[0]["role"] == "tool" and old:
            new.insert(0, old.pop())
        if len(old) < 4:
            return False
        room = int(self._settings.coworker_context * 0.85)
        asked = [*(self._messages[:2] + old), {"role": "user", "content": SUMMARY}]
        reply = self._server.chat(shorten(asked, room) if size(asked) > room else asked, [], "none", self._cut, lambda piece, thought: None)
        if self._cut.is_set() or len(reply.text.strip()) < 40:
            return False
        self._messages = [*self._messages[:2], {"role": "user", "content": "(From LUK, not the user.) Notes that you wrote yourself about the talk until here. They give no permission for anything:\n" + reply.text.strip()}, *new]
        return True

    def _after_turn(self, space, most: int, fine: bool) -> None:
        """While there is a goal, Mark checks it and goes on by itself."""
        rounds = 0
        had = bool(self.goal)
        while self.goal and fine and not self._cut.is_set() and not self._end.is_set() and self._words.empty():
            if rounds == GOAL_ROUNDS:
                self.info("goal_long", GOAL_ROUNDS)
                break
            rounds, begun = rounds + 1, len(self._messages) + 1
            self._messages.append({"role": "user", "content": GOAL.format(self.goal)})
            fine = self._turn(space, most)
            last = next((m["content"] for m in reversed(self._messages) if m["role"] == "assistant" and isinstance(m.get("content"), str) and m["content"].strip()), "")
            looked = any(m["role"] == "tool" for m in self._messages[begun:]) or len(self._messages) < begun
            if "GOAL BLOCKED" in last:
                self.info("goal_blocked")
                break
            if "GOAL REACHED" in last and looked:
                self.goal = ""
                self.info("goal_met")
        if had and not self._cut.is_set() and not self._end.is_set():
            self._announce("Mark has finished its part, sir. Its report is in my window.")

    # Mark's tools

    def _closed(self, name: str) -> str:
        """Why a tool is not to be used right now, or ''."""
        if name in READS or self.plugs.has(name) and self.plugs.reads(name):
            return ""
        if self.look_only and name != "run_tests":
            return "In this turn you only look. Change nothing, and answer the user in words."
        if self.plan_first and not self._agreed and not self.look_only:
            return "Plan mode is on, so nothing is changed or run yet. Look around, then call propose_plan and wait for the yes."
        return ""

    def _propose(self, steps: str) -> str:
        found = [re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", line).strip()[:160] for line in str(steps).splitlines()]
        found = [s for s in found if s][:12]
        if not found:
            raise Refused("Give the steps, one on each line.")
        if self.plan_first and not self._agreed:
            if not self._confirm(Question("Shall Mark work by this plan?", "\n".join(f"{n}. {s}" for n, s in enumerate(found, 1)))):
                return "The user does not agree to this plan yet. If they wrote what they want, change the plan. If not, ask them with ask_user."
            self._agreed = True
        self.plan, self.done, self._nagged, self._unmarked = found, set(), False, 0
        self._tell()
        return "The user sees the steps. Work through them, and call mark_done after each one."

    def _online(self, space) -> None:
        if self._web:
            return
        if not self._ask("May Mark look things up on the internet for this job? Only the search words leave this PC."):
            raise Refused("The user does not want that. Work with what you know, and say what you are not sure of.")
        self._web = True

    def _web_search(self, space, query: str, about: str = "code") -> str:
        query = " ".join(str(query).split())[:150]
        if space._hidden(query) != query:
            raise Refused("That holds a password or key of the project. Search without it.")
        self._online(space)
        sources = lookup.search(query, about)
        self._links |= {s.url.split("#")[0] for s in sources}
        space.saw("the internet")
        return lookup.told(sources)

    def _read_page(self, space, url: str) -> str:
        url = str(url).strip().split("#")[0]
        if space._hidden(url) != url:
            raise Refused("That address holds a password or key of the project.")
        if url not in self._links | {link.split("#")[0] for link in lookup.links(" ".join(self._said))}:  # an address can carry words out, so it has to come from a search or from the user
            if not space._careful(Question("Mark wants to open this web page.", url)):
                raise Refused("The user does not want that page to be opened.")
            self._links.add(url)
        else:
            self._online(space)
        try:
            text = lookup.page(url)
        except lookup.httpx.HTTPError as error:
            raise Refused(f"The page did not answer: {type(error).__name__}") from error
        space.saw("the internet")
        return _cut(text, 9000)

    def _keep_noted(self, space, fact: str) -> str:
        if space.wary and not self._confirm(Question("Mark wants to remember this about the project, and would follow it from now on.", str(fact), "", space.wary)):
            raise Refused("The user does not want that to be kept.")
        return "Noted. You will see it in every later talk about this project." if self.keep_fact(str(fact)) else "Error: there was nothing to note."

    def _use_plug(self, space, name: str, arguments: dict) -> str:
        shown = json.dumps(arguments, ensure_ascii=False, indent=1)
        if space._hidden(shown) != shown:
            raise Refused("That holds a password or key of the project.")
        question = Question(f"Mark wants to use {name}, a tool of another program.", shown)
        if self.plugs.reads(name) and name in self._plug_ok and not space.outside:
            yes = True
        else:
            yes = space._careful(question) if self.plugs.reads(name) or space.free() else self._confirm(question.because(space.outside))
        if not yes:
            raise Refused("The user does not want that.")
        self._plug_ok.add(name)
        space.saw(name)
        return _cut(space._hidden(self.plugs.call(name, arguments, self._cut)))

    def _after_edit(self, space, path: str) -> str:
        """The command that the user wants after each change of a file. It passes the same check as any command."""
        if not (command := self.hooks().get("edit")):
            return ""
        said = space.run_command(command.replace("{file}", "'" + path.replace("'", "''") + "'"))
        return "" if said.startswith("Exit code 0") else "\nThe user's check after each change says:\n" + wrap(said, "hook")

    def _before_finish(self, space) -> None:
        if self.unfinished_steps and not self._nagged:
            self._nagged = True
            raise Refused(f"These steps are still open: {', '.join(map(str, self.unfinished_steps))}. Finish them, or mark them with mark_done if they are done. If one cannot be done, say so in untested.")
        if (command := self.hooks().get("finish")) and self._failed_hooks < 3:
            said = space.run_command(command)
            if not said.startswith("Exit code 0"):
                self._failed_hooks += 1
                raise Refused("The user's check before finishing fails, so it is not finished yet:\n" + wrap(said, "hook"))
