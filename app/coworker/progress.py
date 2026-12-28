"""What Mark says about its work while it works: from what LUK knows for certain, at once, and without disturbing the model."""
import json
import re

from app.coworker.runs import clock

_ASKS = re.compile(
    r"(?:hey |ok |mark[, ]*|now |so |and )*(?:status|progress|update|"
    r"what(?:'s| is| are|re|'re)? ?(?:you )?(?:doing|up to|the status|happening|going on)|what (?:have|did) you (?:done|do)(?: so far)?|how(?:'s| is) it going|how far(?: are you| along)?(?: are you)?|"
    r"are you (?:done|finished|ready|still working|there)(?: yet)?|(?:is it )?(?:done|ready|finished)(?: yet)?|how (?:long|much)(?: longer| more| is left| time)?(?: left| will it take| do you need)?|any (?:news|progress))"
    r"(?: mark| yet| now| so far)?[\s?!.]*", re.I)
_FREE = re.compile(r"surprise me|you (?:decide|choose|pick)|up to you|your (?:choice|call)|dealer'?s choice|whatever you (?:like|want)", re.I)
_BIG = re.compile(r"\b(?:web ?sites?|sites?|landing ?page|portfolio|app|application|program|game|dashboard|panel|tool|platform|shop|store)\b", re.I)
_MAKE = re.compile(r"\b(?:make|build|create|design|develop|want|need)\b", re.I)

BRAINSTORM = """

(From LUK, not the user.) This is a new project, and the user likes to think it through with you first. Before you write any file, call ask_user once: in the question itself, name three clearly different directions for it, one on each line: a short name, its look, and one feature that nobody expects. Say which one you recommend. Give only the three short names as options, and "Surprise me" (in the user's language) as the fourth. Ask nothing else. After the answer, propose the plan and build it."""
FREE_HAND = """

(From LUK, not the user.) The user leaves the choice to you and wants to be surprised. Ask nothing about look, content or features. Choose one bold, clear idea yourself, with one feature that nobody expects, say it in one sentence, and build it well."""


def listed(text: object, slashes: bool = False) -> list[str]:
    """What the model gave as a list: one on each line, as it was asked, or as JSON, or all on one line."""
    if isinstance(text, str) and text.lstrip().startswith("["):
        try:
            text = json.loads(text)
        except ValueError:
            pass
    lines = [str(t) for t in text] if isinstance(text, list) else str(text or "").splitlines()
    if slashes and len(lines) == 1:
        lines = re.split(r"\s+/\s+(?=[a-z])", lines[0])
    found = [re.sub(r"^\s*(?:\d+[.)]|[-*•])\s+", "", line).strip() for line in lines]
    return [f for f in found if f]


def short_options(options: list[str]) -> tuple[list[str], str]:
    """Names for the buttons, and what belongs into the question because it is too long for a button."""
    if all(len(o) <= 60 for o in options):
        return options, ""
    names = [re.split(r"\s+[—–-]\s+|:\s|\s\(", o, maxsplit=1)[0].strip(" *\"'")[:60] for o in options]
    return names, "\n" + "\n".join(f"• {o}" for o in options if len(o) > 60)


def asks_how_far(text: str) -> bool:
    """A question about the work itself, and nothing more: anything else goes to the model."""
    return bool(_ASKS.fullmatch(" ".join(text.split())))


def free_hand(text: str) -> bool:
    return bool(_FREE.search(text))


def is_big(text: str) -> bool:
    """A new thing to make that is described so briefly that much is open."""
    return len(text) < 420 and bool(_BIG.search(text) and _MAKE.search(text))


def _what(now: str) -> str:
    name, _, about = now.partition(" ")
    about = " ".join(about.split())[:70]
    known = {
        "think": "I'm thinking about the next step", "answer": "I'm writing to you", "write_file": f"I'm writing {about}",
        "edit_file": f"I'm changing {about}", "read_file": f"I'm reading {about}", "look_at_page": f"I'm looking at {about} in a browser",
        "try_page": f"I'm clicking through {about} to test it", "run_python": f"I'm running {about}", "run_tests": "I'm running the tests",
        "run_command": f"I'm running a command: {about}", "wait_for_run": "I'm waiting for a program that runs in the background",
        "build_exe": "I'm building the .exe", "hand_over": "I'm finishing up", "compact": "I'm shortening my notes",
        "look_at_picture": f"I'm looking at {about}", "web_search": f"I'm looking up {about}", "propose_plan": "I'm making the plan",
    }
    return known.get(name, "I'm working on the project")


def told(state: str, now: str, wrote: int, worked: float, plan: list[str], done: set[int], changed: list[str], last: str = "") -> str:
    """A few plain sentences: what is done, what it does now, what comes next."""
    span = clock(worked)
    if state in ("planning", "loading"):
        return "I'm still loading. I start as soon as I'm ready."
    what, parts = _what(now), []
    if now.startswith(("write_file", "edit_file")) and wrote > 400:
        what += f" (about {max(10, round(wrote / 38, -1)):.0f} lines so far)"
    parts.append(f"{span} in. Right now {what}.")
    if plan:
        ready, open_ = [plan[n - 1] for n in sorted(done)], [s for n, s in enumerate(plan, 1) if n not in done]
        if ready:
            parts.append("Done: " + "; ".join(s.rstrip(".") for s in ready) + ".")
        if open_:
            parts.append("Next: " + "; ".join(s.rstrip(".") for s in open_[:2]) + f" and {len(open_) - 2} more steps" * (len(open_) > 2) + ".")
    elif changed:
        parts.append("Files so far: " + ", ".join(changed[-6:]) + ".")
    if last:
        parts.append("Found in my last test and still to fix: " + last.splitlines()[0].split(", Error:")[0])
    return " ".join(parts)
