"""What LUK knows about the user. It stays in data/memory.json on this PC, and the user can read, change and delete all of it."""
import datetime as dt
import difflib
import json
import logging
import re
import threading
from collections.abc import Callable

from app.memory.respect import holy
from app.memory.store import Store
from app.tools.base import ToolError

log = logging.getLogger("luk")
KINDS = ("about", "preference", "project", "instruction", "task", "moment")
MOST = {"about": 40, "preference": 40, "project": 20, "instruction": 20, "task": 40, "moment": 12}
MOST_TALKS = 60
_SECRET = re.compile(r"\b(password|passcode|pin (?:code|number)|card number|cvv|iban|api key|secret key|recovery (?:code|phrase))\b", re.I)
_NAME = re.compile(r"(?:my name(?:'s| is)|i am called) (?P<name>[^\W\d_]+(?: [^\W\d_]+)?)$", re.I)
_ADDRESS = re.compile(r"(?:always |please )?(?:call|address) me(?: as)? (?P<en>[^\W\d_]+(?: [^\W\d_]+)?)$", re.I)
_KIND = [(kind, re.compile(words, re.I)) for kind, words in (
    ("instruction", r"^(?:always|never|don't|do not|from now on|when i|if i)\b"),
    ("project", r"\b(?:project|working on|building|developing|making a|writing a)\b"),
    ("preference", r"\b(?:like|love|prefer|hate|enjoy|favou?rite|can't stand)\b"),
)]
_COMMON = set("the that this with what when where which about from have has had was were are you your his her they them and for not but can could would "
              "will did does how who why like just some any all our out into then than there here please user luk luke tell know remember".split())
_PAST = re.compile(r"\b(yesterday|last (?:time|night|week|session)|earlier|before|previous|we (?:talk|discuss|sp[eo]ke?)\w*|did (?:i|we)|remember)\b", re.I)
LEARN = """You keep the memory of LUK, a voice assistant. Read the conversation and reply with JSON only.
"summary": one short sentence saying what the user and LUK talked about or worked on, with the concrete subject. Leave it empty for small talk and simple commands such as opening apps, volume, time or music.
"facts": lasting things that the USER said about themselves: name, projects, plans, preferences, standing instructions. Write each as a short sentence about "the user". Leave the list empty if there are none. Never add anything that the user did not say, and nothing that only matters today.
"moment": one funny or typical thing that the user really said or did in this talk, as a short sentence about "the user", to recall with a smile later. Leave it empty if there was none, or if the talk was sad or private."""
SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}, "facts": {"type": "array", "items": {"type": "string"}, "maxItems": 4}, "moment": {"type": "string"}},
          "required": ["summary", "facts", "moment"]}


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def words(text: str) -> set[str]:
    """The first five letters of each word that carries meaning. That is enough to join 'projects' and 'project'."""
    return {w[:5] for w in re.findall(r"[^\W\d_]{3,}", text.lower()) if w not in _COMMON}


def day(moment: str) -> str:
    days = (dt.date.today() - dt.date.fromisoformat(moment[:10])).days
    return "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago" if days < 14 else f"on {dt.date.fromisoformat(moment[:10]):%d %B}"


def to_third(text: str) -> str:
    """'I like my tea black' becomes 'the user like the user's tea black', which Qwen reads correctly and never takes for itself."""
    swap = {"i": "the user", "i'm": "the user is", "i've": "the user has", "i'd": "the user would", "i'll": "the user will", "my": "the user's",
            "me": "the user", "mine": "the user's", "am": "is", "myself": "the user"}
    return re.sub(r"[A-Za-z']+", lambda m: swap.get(m.group().lower(), m.group()), text)


def to_second(text: str) -> str:
    """The same facts, told to the user."""
    for pattern, new in ((r"\bthe user's\b", "your"), (r"\bthe user is\b", "you are"), (r"\bthe user has\b", "you have"), (r"\bthe user (\w+)s\b", r"you \1"),
                         (r"\bthe user\b", "you"), (r"\bi(?:'m| am)\b", "you are"), (r"\bi\b", "you"), (r"\bmy\b", "your"), (r"\bme\b", "you")):
        text = re.sub(pattern, new, text, flags=re.I)
    return text


class Memory:
    def __init__(self, store: Store | None = None, unread: Store | None = None):
        self._store = store or Store("memory", {"name": "", "address": "", "items": [], "talks": []})
        # The conversation since the last summary. It is on disk, so nothing is lost when LUK or the PC stops
        self._unread = unread or Store("unread", [])
        self._change = threading.RLock()
        self.forget_also: Callable[[], None] = lambda: None  # the engine keeps the words of the current work

    # Reading

    @property
    def address(self) -> str:
        return "" if holy(self._store.value["address"]) else self._store.value["address"]

    @property
    def name(self) -> str:
        return self._store.value["name"]

    @property
    def items(self) -> list[dict]:
        return self._store.value["items"]

    @property
    def talks(self) -> list[dict]:
        return self._store.value["talks"]

    @property
    def tasks(self) -> list[str]:
        return [i["text"] for i in self.items if i["kind"] == "task"]

    def prompt(self) -> str:
        """What always goes to Qwen. Short, because Ollama keeps the answer to it in its cache."""
        lines = [f"- The user's name is {self.name}."] if self.name else []
        if self.address:
            lines.append(f"- Address the user as \"{self.address}\", never as sir.")
        lines += [f"- Standing instruction: {i['text']}" for i in self.items if i["kind"] == "instruction"]
        lines += [f"- An old moment you may allude to once in a while, if it fits: {i['text']}" for i in [i for i in self.items if i["kind"] == "moment"][-2:]]
        return "\n\nFrom your memory:\n" + "\n".join(lines) if lines else ""

    def relevant(self, request: str, most: int = 6) -> str:
        """The memories that fit this request, for the end of the user's message."""
        wanted = words(request)
        past = bool(_PAST.search(request))
        personal = bool(re.search(r"\b(?:my|me|i|mine)\b", request, re.I))
        scored = []
        for item in self.items:
            if item["kind"] != "instruction" and (score := len(wanted & words(item["text"]))) or (personal and item["kind"] == "project" and "proj" in request.lower()):
                scored.append((score or 1, f"{day(item['at'])}, {item['kind']}: {to_third(item['text'])}"))
        for age, talk in enumerate(reversed(self.talks)):
            score = len(wanted & words(talk["text"])) + (0.5 if past and age < 3 else 0)
            if score:
                scored.append((score - age / 100, f"conversation {day(talk['at'])}: {talk['text']}"))
        found = [line for _, line in sorted(scored, reverse=True)[:most]]
        if found:
            return "\n(From your memory: " + "; ".join(found) + ")"
        return "\n(Your memory holds nothing about this. If the user asks what you remember, say so.)" if past else ""

    # Tools

    def remember(self, fact: str) -> str:
        fact = re.sub(r"^that ", "", fact.strip().rstrip("."), flags=re.I)
        if _SECRET.search(fact):
            raise ToolError("I'd rather not keep secrets like that in a plain file, sir.")
        if holy(fact) and (_NAME.search(fact) or _ADDRESS.search(fact) or re.search(r"\b(?:call|address)\b", fact, re.I)):
            raise ToolError("That name I leave to a higher authority, sir. I'll keep calling you as before.")
        if m := _NAME.search(fact):
            self._set(name=m["name"].title())
            return f"A pleasure, {m['name'].title()}. I'll remember that."
        if m := _ADDRESS.search(fact):
            address = m["en"]
            self._set(address="" if address.lower() == "sir" else address)
            return f"As you wish, {address}."
        self.add(fact, next((kind for kind, pattern in _KIND if pattern.search(fact)), "about"))
        return "I'll remember that."

    def add(self, text: str, kind: str, learned: bool = False) -> None:
        with self._change:
            kept = [i for i in self.items if i["text"].lower() != text.lower()]
            same = [i for i in kept if i["kind"] == kind]
            if len(same) >= MOST[kind]:
                kept.remove(same[0])
            self._set(items=[*kept, {"kind": kind, "text": text, "at": _now(), "learned": learned}])

    def tell_name(self) -> str:
        return f"Your name is {self.name}, sir." if self.name else "You haven't told me your name yet, sir. Say: my name is, and then your name."

    def recall(self) -> str:
        known = [f"your name is {self.name}"] if self.name else []
        known += [to_second(i["text"]) for i in self.items if i["kind"] != "task"][-6:]
        if not known:
            return "I know nothing about you yet, sir. Tell me something and I'll remember it."
        more = len([i for i in self.items if i["kind"] != "task"]) - 6
        return "I remember this: " + "; ".join(known) + "." + (f" And {more} more things. The memory page shows them all." if more > 0 else "")

    def recall_talks(self, when: str) -> str:
        """when is today, yesterday or last."""
        talks = self.talks
        if when in ("today", "yesterday"):
            talks = [t for t in talks if day(t["at"]) == when]
        if not talks:
            return "I have no record of a conversation then, sir."
        return "; ".join(f"{day(t['at'])}, {t['text'].rstrip('.')}" for t in talks[-3:]).capitalize() + "."

    def forget(self, fact: str) -> str:
        with self._change:
            if self._all(fact):
                self._set(name="", address="", items=[], talks=[])
                self._unread.set([])
                self.forget_also()
                return "Forgotten, all of it."
            wanted = words(fact)
            entries = [*self.items, *self.talks]
            score, match = max(((len(wanted & words(e["text"])) + difflib.SequenceMatcher(None, fact.lower(), e["text"].lower()).ratio(), i, e)
                                for i, e in enumerate(entries)), key=lambda s: s[:2], default=(0, 0, None))[::2]
            if score < 1:
                raise ToolError("I have nothing like that in memory.")
            self.delete(match)
            return f"Forgotten: {to_second(match['text'])}."

    @staticmethod
    def _all(fact: str) -> bool:
        return fact.lower().strip() in ("everything", "all of it", "it all", "everything about me")

    def forget_question(self, fact: str) -> str | None:
        return "Shall I forget everything I know about you?" if self._all(fact) else None

    def add_task(self, task: str) -> str:
        self.add(task.strip().rstrip("."), "task")
        return f"Noted: {to_second(task.strip().rstrip('.'))}."

    def finish_task(self, task: str) -> str:
        wanted = words(task)
        open_ones = [i for i in self.items if i["kind"] == "task"]
        found = max(open_ones, key=lambda i: len(wanted & words(i["text"])), default=None)
        if not found or not wanted & words(found["text"]):
            raise ToolError("I have no open task like that.")
        self.delete(found)
        left = len(open_ones) - 1
        return f"Well done, sir. {left} left." if left else "Well done, sir. That was the last one."

    def list_tasks(self) -> str:
        return "Still open: " + "; ".join(to_second(t) for t in self.tasks[-6:]) + "." if self.tasks else "Nothing is open, sir."

    # The memory page

    def edit(self, entry: dict, text: str) -> None:
        with self._change:
            entry = next((e for e in [*self.items, *self.talks] if e == entry), None)
            if entry and text.strip():
                entry["text"] = text.strip()
                self._set()

    def delete(self, entry: dict) -> None:
        with self._change:
            self._set(items=[i for i in self.items if i != entry], talks=[t for t in self.talks if t != entry])

    def set_name(self, name: str, address: str) -> bool:
        """False if one of them is a name that LUK does not call people. Nothing changes then."""
        if holy(name) or holy(address):
            return False
        self._set(name=name.strip(), address="" if address.strip().lower() == "sir" else address.strip())
        return True

    def _set(self, **parts) -> None:
        with self._change:
            self._store.set({**self._store.value, **parts})

    # Learning from conversations

    def heard(self, role: str, text: str) -> None:
        if text and not _SECRET.search(text):
            self._unread.set([*self._unread.value, [role, text[:400]]][-40:])

    @property
    def worth_reading(self) -> bool:
        said = [t for role, t in self._unread.value if role == "user"]
        return len(said) >= 2 and sum(len(t) for t in said) > 60

    def learn(self, answer: Callable[[str, str, dict], str]) -> bool:
        """Turn the last conversation into one line and a few facts. answer(rules, text, schema) is Qwen; it may give up and return ''."""
        lines = self._unread.value
        if not self.worth_reading:
            self._unread.set([])
            return False
        told = "\n".join(f"{'User' if role == 'user' else 'LUK'}: {text}" for role, text in lines)
        reply = answer(LEARN, told, SCHEMA)
        if not reply:
            return False  # the user spoke, so this waits for the next quiet moment
        try:
            found = json.loads(reply)
        except ValueError:
            log.warning("memory: Qwen's answer was not JSON")
            self._unread.set([])
            return False
        summary, facts = str(found.get("summary", "")).strip(), found.get("facts") or []
        with self._change:
            if len(summary) > 15:
                self._set(talks=[*self.talks, {"text": summary[:240], "at": _now()}][-MOST_TALKS:])
            said = words(" ".join(text for role, text in lines if role == "user"))
            known = [words(i["text"]) for i in self.items]
            for fact in facts[:4]:
                fact = str(fact).strip().rstrip(".")
                carried = words(fact)
                # Kept only if the user really used these words, and if it is new
                if not carried or len(carried & said) < 0.6 * len(carried) or _SECRET.search(fact) or any(len(carried & k) >= 0.7 * len(carried) for k in known):
                    continue
                if m := re.search(r"name is ([^\W\d_]+)$", fact, re.I):
                    if not self.name:
                        self._set(name=m.group(1).title())
                    continue
                self.add(fact, next((kind for kind, pattern in _KIND if pattern.search(fact)), "about"), learned=True)
            moment = str(found.get("moment") or "").strip().rstrip(".")
            carried = words(moment)
            if len(carried) >= 2 and len(carried & said) >= 0.5 * len(carried) and not _SECRET.search(moment) and not any(len(carried & k) >= 0.7 * len(carried) for k in known):
                self.add(moment, "moment", learned=True)
        self._unread.set(self._unread.value[len(lines):])
        log.info("memory: read the last conversation")
        return True
