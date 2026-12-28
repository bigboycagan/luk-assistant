"""What makes LUK this user's own: habits, small true observations, and the tone that fits the moment.

Everything here is counted from things that really happened, in plain sentences the user can read and delete. It never leaves this PC.
"""
import datetime as dt
import logging
import random
import re
import threading
import time
from collections import deque

from app.memory.store import Store

log = logging.getLogger("luk")
DAYS = 21  # how long a use counts
OFTEN = 4  # different days that make a habit
NEAR = 45  # minutes around the usual time
_KEPT = {"open_app": "application_name", "open_website": "url", "play_online": "song", "open_favourite": "name", "start_mode": "name"}

_SAD = re.compile(r"\b(?:sad|depressed|lonely|cry(?:ing)?|died|dead|death|funeral|hospital|broke up|heartbroken|hurts?|sick|ill|scared|anxious|panic)\b", re.I)
_TIRED = re.compile(r"\b(?:tired|exhausted|sleepy|long day|worn out)\b", re.I)
_CROSS = re.compile(r"\b(?:fuck\w*|damn|stupid|useless|annoy\w+|angry)\b", re.I)
_GLAD = re.compile(r"\b(?:we did it|it works|finally|yes+!|awesome|won|passed)\b", re.I)

# What LUK may say about something that happened. {n} is a number, {what} a name, {time} the clock
TEASES = {
    "en": {
        "again": ["That's {n} times for {what} now, sir. Stubborn, and I mean it as praise.", "{what}, number {n}. I do admire somebody who never gives up, sir.",
                  "{what} once more. You are nothing if not persistent, sir."],
        "cut": ["You've cut me off {n} times in a few minutes, sir. I'll try speaking in telegrams.", "That was interruption number {n}, sir. I've stopped taking it personally."],
        "late": ["It's {time}, sir. Sleep is said to be rather good.", "{time}, and still going. The owls have started taking notes, sir."],
        "claps": ["Entrance number {n} today, sir. The audience is begging for an interval.", "{n} entrances in one day, sir. Even rock stars do one."],
        "habit": ["{what} at this hour. I could set my clock by you, sir.", "Right on time for {what}, sir. A creature of habit, I see."],
        "swap": ["{n} songs in a few minutes, sir. The right one must be terrified by now.", "That's {n} songs already. A hard listener to please, sir."],
    },
}
MOOD = {
    "sad": "The user sounds sad or worried. Be warm and serious: no jokes, no teasing, no praise. Keep it short and kind.",
    "tired": "The user sounds tired. Be gentle and brief, and take work off their hands.",
    "cross": "The user is annoyed. Skip jokes and praise, and get straight to the point.",
    "glad": "The user is pleased about something. Share the joy in a few words.",
}


def mood(text: str) -> str:
    return next((name for name, words in (("sad", _SAD), ("tired", _TIRED), ("cross", _CROSS), ("glad", _GLAD)) if words.search(text)), "")


class Personal:
    def __init__(self, store: Store | None = None, chance: random.Random | None = None):
        self._store = store or Store("personal", {})
        self._chance, self._lock = chance or random.Random(), threading.Lock()
        self._lately: deque[tuple[float, str, str]] = deque(maxlen=60)  # (when, kind, what) since LUK started
        self._teased = -1e9
        self._ready: tuple[str, dict] | None = None  # an observation that waits for its moment

    def _get(self, name: str, default):
        return self._store.value.get(name, default)

    def _set(self, **parts) -> None:
        with self._lock:
            self._store.set({**self._store.value, **parts})

    # What happened

    def did(self, tool: str, arguments: dict, now: dt.datetime | None = None) -> None:
        """The user had LUK do this, and it worked."""
        now, clock = now or dt.datetime.now(), time.monotonic()
        what = str(arguments.get(_KEPT.get(tool, ""), "")).strip()
        self._lately.append((clock, tool, what.lower()))
        if tool in _KEPT and what and what.lower() not in self._get("not", []):
            start = (now - dt.timedelta(days=DAYS)).isoformat()
            uses = [u for u in self._get("uses", []) if u["at"] >= start]
            usual = self.usual(tool, what, now)
            self._set(uses=[*uses, {"tool": tool, "what": what, "at": now.isoformat(timespec="minutes")}][-600:])
            same = sum(1 for at, t, w in self._lately if t == tool and w == what.lower() and clock - at < 600)
            songs = len({w for at, t, w in self._lately if t == "play_online" and clock - at < 420})
            if same >= 3:
                self._ready = "again", {"n": same, "what": what}
            elif tool == "play_online" and songs >= 4:
                self._ready = "swap", {"n": songs}
            elif usual:
                self._ready = "habit", {"what": what}
        elif tool == "clap":
            today = [d for d in self._get("claps", []) if d[:10] == now.date().isoformat()]
            self._set(claps=[*today, now.isoformat(timespec="minutes")][-50:])
            if len(today) + 1 >= 5:
                self._ready = "claps", {"n": len(today) + 1}
        if 2 <= now.hour < 5 and not self._ready and self._get("late", "") != now.date().isoformat():
            self._ready = "late", {"time": f"{now:%H:%M}"}

    def cut_off(self) -> None:
        """The user spoke into LUK's words."""
        clock = time.monotonic()
        self._lately.append((clock, "cut", ""))
        times = sum(1 for at, tool, _ in self._lately if tool == "cut" and clock - at < 600)
        if times >= 3:
            self._ready = "cut", {"n": times}

    def tease(self, lang: str, text: str = "", always: bool = False) -> str:
        """Now and then one remark about something that really happened, or ''. Never in a sad, tired or angry moment."""
        ready, self._ready = self._ready, None
        clock = time.monotonic()
        if self._lately and clock - self._lately[-1][0] > 600:  # its moment has passed
            return ""
        if not ready or mood(text) in ("sad", "tired", "cross") or not always and (clock - self._teased < 25 * 60 or self._chance.random() > 0.6):
            return ""
        self._teased = clock
        kind, values = ready
        if kind == "late":
            self._set(late=dt.date.today().isoformat())
        said = self._get("said", [])
        lines = TEASES[lang][kind]
        line = self._chance.choice([one for one in lines if one not in said] or lines)
        self._set(said=[*said, line][-8:])
        return line.format(**values)

    # Habits

    def usual(self, tool: str, what: str, now: dt.datetime) -> bool:
        return self._days(tool, what, now) >= OFTEN

    def _days(self, tool: str, what: str, now: dt.datetime) -> int:
        """On how many other days it was used around this time."""
        minute, found = now.hour * 60 + now.minute, set()
        for use in self._get("uses", []):
            at = dt.datetime.fromisoformat(use["at"])
            apart = abs(at.hour * 60 + at.minute - minute)
            if use["tool"] == tool and use["what"].lower() == what.lower() and min(apart, 1440 - apart) <= NEAR and at.date() != now.date() and (now - at).days <= DAYS:
                found.add(at.date())
        return len(found)

    @property
    def habits(self) -> list[dict]:
        """For the memory page: what is done at which time, and how often."""
        groups: dict[tuple, list] = {}
        for use in self._get("uses", []):
            groups.setdefault((use["tool"], use["what"].lower()), []).append(use)
        found = []
        for (tool, _), uses in groups.items():
            best, centre = 0, None
            for use in uses:
                at = dt.datetime.fromisoformat(use["at"])
                minute = at.hour * 60 + at.minute
                days = {o["at"][:10] for o in uses if min(abs((m := int(o["at"][11:13]) * 60 + int(o["at"][14:16])) - minute), 1440 - abs(m - minute)) <= NEAR}
                if len(days) > best:
                    best, centre = len(days), at
            if best >= OFTEN:
                found.append({"tool": tool, "what": uses[-1]["what"], "time": f"{centre:%H:%M}", "days": best})
        return sorted(found, key=lambda h: -h["days"])

    def offer(self, now: dt.datetime | None = None) -> dict | None:
        """A habit whose time has come and that has not happened today. Each is offered once a day."""
        now = now or dt.datetime.now()
        today = now.date().isoformat()
        offered = [o for o in self._get("offered", []) if o[0] == today]
        for habit in self.habits:
            hour, minute = map(int, habit["time"].split(":"))
            late = now.hour * 60 + now.minute - hour * 60 - minute
            key = [today, habit["what"].lower()]
            if 0 <= late <= 30 and key not in offered and not any(u["at"][:10] == today and u["what"].lower() == habit["what"].lower() for u in self._get("uses", [])):
                self._set(offered=[*offered, key])
                return habit
        return None

    def forget_habit(self, what: str) -> None:
        """Delete it, and do not count it again."""
        self._set(uses=[u for u in self._get("uses", []) if u["what"].lower() != what.lower()], **{"not": [*self._get("not", []), what.lower()][-50:]})

    @staticmethod
    def call_for(habit: dict) -> tuple[str, dict]:
        extra = {"service": "spotify"} if habit["tool"] == "play_online" else {}
        return habit["tool"], {_KEPT[habit["tool"]]: habit["what"], **extra}

    def clear(self) -> None:
        self._store.set({})
        self._lately.clear()
        self._ready = None

    # Tone

    def note(self, text: str, now: dt.datetime | None = None) -> str:
        """For the end of the user's message: what the moment asks for."""
        now = now or dt.datetime.now()
        if found := mood(text):
            return f"\n({MOOD[found]})"
        return "\n(It is the middle of the night. Speak calmly and briefly, without a word about the hour.)" if now.hour < 5 else ""
