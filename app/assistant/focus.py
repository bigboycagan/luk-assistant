"""The work that LUK and the user are in the middle of, so that a side request, a "wait" or a restart does not make LUK forget it."""
import re
import time

from app.memory.memory import _SECRET, words
from app.memory.store import Store

_FILL = r"(?:okay|ok|please|luke?|sir|no|hey|now|just)"
_WAIT = (r"(?:wait(?: up| there| (?:a|one) (?:moment|minute|second|sec))?|hold (?:on|it|up)(?: (?:a|one) (?:moment|minute|second|sec))?|(?:give me )?(?:a|one) (?:moment|minute|second|sec))")
_STOP = r"(?:stop(?: it| that| talking| there| now)?|enough|cut it out)"
_HUSH = r"(?:shut up|shush|hush|(?:be )?quiet|silence)"
_ALL = rf"(?:{_FILL}[\s,.!]+)*(?:(?:{{0}})[\s,.!]*)(?:(?:{_FILL}|{_WAIT}|{_STOP}|{_HUSH})[\s,.!]*)*"
HOLD = re.compile(_ALL.replace("{0}", f"{_WAIT}|{_STOP}|{_HUSH}").replace("{{", "{").replace("}}", "}"), re.I)
HUSH = re.compile(rf"\b{_HUSH}\b", re.I)
_BACK = re.compile(
    rf"(?:{_FILL}[\s,]+|so[\s,]+|alright[\s,]+|all right[\s,]+|right[\s,]+|anyway[\s,]+)*(?:"
    r"(?:let(?:'?s| us) |we (?:can|should) |can we |shall we )?(?:get|go|come|return|head|jump) ?(?:back )?to (?:the |our |my |that |what )?(?:work|task|job|project|plan|topic|business|we were (?:doing|saying|talking about|at)|it)"
    r"|back to (?:the |our |my )?(?:work|task|job|project|plan|topic|business|it)"
    r"|(?:let(?:'?s| us) )?(?:continue|carry on|go on|keep going|resume|pick up)(?: (?:with )?(?:(?:the |our |my |that )?(?:work|task|job|project|plan)|where we (?:left off|were|stopped)|what we were (?:doing|saying)|from where we left off))?"
    r"|where (?:were|was|did) (?:we|i)(?: leave off| stop)?|what were we (?:doing|working on|talking about|saying)"
    r")(?:[\s,]+(?:then|now|again|please|sir|luke?))*", re.I)
_PLAN = re.compile(
    r"\b(?:let(?:'?s| us) (?!go\b|see\b|get back|continue|play\b|listen|open\b)\w+|we(?:'re| are) going to|i(?:'m| am) (?:going to|trying to|working on|building|making|writing)|i (?:want|need|would like) to (?!hear|listen|play\b|know|sleep|watch|see\b|open\b)\w+|"
    r"help me (?:with|to|\w+))", re.I)
KEEP = 36  # lines
FRESH = 14 * 3600  # seconds after which the work is no longer "our work"


def holds(text: str) -> bool:
    return bool(HOLD.fullmatch(text.strip(" .!?…\"'")))


def hushes(text: str) -> bool:
    return holds(text) and bool(HUSH.search(text))


def returns(text: str) -> bool:
    return bool(_BACK.fullmatch(text.strip(" .!?…\"'")))


class Focus:
    """Written to disk at every line. It holds the words of the last work only, and 'forget everything' empties it."""

    def __init__(self, store: Store | None = None):
        self._store = store or Store("focus", {})
        self.side = 0  # side requests since the last word about the work

    def _get(self, name: str, default):
        return self._store.value.get(name, default)

    def _set(self, **parts) -> None:
        self._store.set({**self._store.value, **parts})

    @property
    def goal(self) -> str:
        return self._get("goal", "")

    @property
    def request(self) -> str:
        """What LUK was doing on the computer when it was stopped."""
        return self._get("request", "")

    @property
    def lines(self) -> list:
        return self._get("lines", [])

    @property
    def fresh(self) -> bool:
        return time.time() - self._get("at", 0) < FRESH and bool(self.request or self.goal or len(self.lines) >= 2)

    @property
    def recent(self) -> bool:
        """The user may well come back to it without LUK's name."""
        return self.fresh and time.time() - self._get("at", 0) < 15 * 60

    def heard(self, role: str, text: str) -> None:
        """A line of the conversation that is not a side request."""
        if not text or _SECRET.search(text):
            return
        self.side = 0
        parts = {}
        if role == "user" and len(text.split()) >= 4 and _PLAN.search(text) and not text.strip().endswith("?"):
            if not self.goal or not words(text) & words(self.goal):
                parts = {"goal": text[:400]}
        self._set(**parts, lines=[*self.lines, [role, text[:500]]][-KEEP:], at=time.time())

    @property
    def job(self) -> str:
        """The background tool that was doing the request, if there was one."""
        return self._get("job", "") if self.request else ""

    def stopped(self, request: str, job: str = "") -> None:
        self._set(request=request[:2000], job=job, at=time.time())

    def done(self) -> None:
        if self.request:
            self._set(request="")

    def clear(self) -> None:
        self._store.set({})

    def told(self) -> str:
        """The work so far, for the model."""
        told = "\n".join(f"{'User' if role == 'user' else 'You'}: {text}" for role, text in self.lines[-22:])
        return (f"The work began with these words of the user: \"{self.goal}\"\n" if self.goal else "") + f"What was said, oldest first:\n{told}"

    def note(self) -> str:
        return ("\n(The user returns to the work that you two were doing before the interruption.\n" + self.told() +
                "\nIn your first sentence name the work and the point that you had reached. Then go straight on with the next step of it, or ask the one question that is open. "
                "Leave out songs, apps and other side matters. Never say that you do not know what the work was.)")
