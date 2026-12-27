"""What the user can type to Mark with a slash in front. LUK carries it out itself, so it works the same every time.

What LUK answers goes into the window as ("info", "key|part|part"), and the window has the words for it."""
import re
import time

from app.coworker.plugs import split
from app.coworker.safeguard import classify

ALL = ("plan", "goal", "review", "rewind", "compact", "memory", "remember", "forget", "context", "rules", "hook", "mcp", "new", "help")
_REVIEW = """Review the code{about}. Change nothing in this turn. {what} Look for real faults: wrong results, crashes, lost data, security holes, and missing cases. Read the code around a change before you judge it, and run the tests if there are any. Leave out matters of taste. Then list what you found, the worst first, each with file and line, what goes wrong, and how to fix it. If you find nothing, say so."""


def clean(part: object) -> str:
    return str(part).replace("|", "/").replace("\n", " ")


def run(desk, text: str) -> bool:
    """True if it was a command. Some of them give Mark work, and that then goes on as a message."""
    found = re.fullmatch(r"/([a-z]+)(?:\s+(.*))?", text.strip(), re.S)
    if not found or found[1] not in ALL:
        return False
    getattr(_Do, found[1])(desk, (found[2] or "").strip())
    return True


class _Do:
    @staticmethod
    def help(desk, _rest):
        desk.info("help")

    @staticmethod
    def plan(desk, rest):
        if rest:  # for this one request
            desk.plan_once = not desk.plan_first
            desk.plan_first = True
            return desk.tell_mark(rest, "/plan " + rest)
        desk.plan_first = not desk.plan_first
        desk.info("plan_on" if desk.plan_first else "plan_off")

    @staticmethod
    def goal(desk, rest):
        if rest.lower() in ("", "off", "clear", "stop"):
            if desk.goal and not rest:
                return desk.info("goal_is", desk.goal)
            desk.goal = ""
            return desk.info("goal_off")
        desk.goal = rest[:1000]
        desk.tell_mark(rest, "/goal " + rest)
        desk.info("goal_on")

    @staticmethod
    def review(desk, rest):
        changed = desk.changes()
        what = "Call show_changes first: it gives what was changed so far." if changed else "Nothing was changed yet, so look at the whole project."
        desk.look_only = True
        desk.tell_mark(_REVIEW.format(about=f", with an eye on: {rest}" if rest else "", what=what), "/review " + rest)

    @staticmethod
    def rewind(desk, rest):
        points = desk.points()
        if not rest.isdigit():
            return desk.info("points", " ; ".join(f"{n}. {time.strftime('%H:%M', time.localtime(p['at']))} {clean(p['said'])[:60]}" for n, p in list(enumerate(points, 1))[-10:])) if points else desk.info("no_points")
        desk.rewind(int(rest) - 1)

    @staticmethod
    def compact(desk, _rest):
        desk.shorten_now()

    @staticmethod
    def new(desk, rest):
        desk.fresh(rest)

    @staticmethod
    def memory(desk, _rest):
        facts = desk.facts()
        desk.info("facts", " ; ".join(f"{n}. {clean(f)}" for n, f in enumerate(facts, 1))) if facts else desk.info("no_facts")

    @staticmethod
    def remember(desk, rest):
        desk.info("kept" if rest and desk.keep_fact(rest) else "not_kept")

    @staticmethod
    def forget(desk, rest):
        desk.info("forgotten" if rest.isdigit() and desk.drop_fact(int(rest) - 1) else "no_facts")

    @staticmethod
    def rules(desk, _rest):
        name = desk.take_rules()
        desk.info("rules", name) if name else desk.info("no_rules")

    @staticmethod
    def context(desk, _rest):
        desk.info("context", *desk.room())

    @staticmethod
    def hook(desk, rest):
        when, _, command = rest.partition(" ")
        when = {"edit": "edit", "after-edit": "edit", "finish": "finish", "before-finish": "finish"}.get(when.lower())
        hooks = desk.hooks()
        if not when:
            return desk.info("hooks", clean(hooks.get("edit") or "-"), clean(hooks.get("finish") or "-"))
        command = command.strip()
        if command.lower() in ("", "off"):
            desk.set_hook(when, "")
            return desk.info("hook_off")
        verdict, why = classify(command)
        if verdict == "refuse":
            return desk.info("refused_hook", why)
        desk.info("hook_on" if desk.set_hook(when, command) else "no_project")

    @staticmethod
    def mcp(desk, rest):
        act, _, more = rest.partition(" ")
        name, _, command = more.strip().partition(" ")
        if act == "add" and re.fullmatch(r"[\w-]{1,24}", name) and split(command)[1]:
            desk.plugs.add(name, command.strip())
            return desk.info("plug_on", name)
        if act == "remove" and desk.plugs.remove(name):
            return desk.info("plug_off", name)
        names = desk.plugs.store.value
        desk.info("plugs", ", ".join(names) or "-", clean("; ".join(desk.plugs.faults)) or "-")
