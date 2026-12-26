"""Reminders and timers. They survive a restart, and one that came due meanwhile is told at the next start."""
import datetime as dt
import re
import threading
from collections.abc import Callable

from app.memory.store import Store
from app.tools.base import ToolError

_WORDS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {
    "a": 1, "an": 1, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45, "forty-five": 45, "fifty": 50, "sixty": 60,
    "ninety": 90, "a couple of": 2, "half an": 0.5, "half a": 0.5}
_NUMBER = r"(\d+(?:\.\d+)?|" + "|".join(sorted(map(re.escape, _WORDS), key=len, reverse=True)) + ")"
_SPAN = re.compile(rf"\b{_NUMBER}[ -](second|minute|hour|day)s?\b( and a half)?", re.I)
_CLOCK = re.compile(r"\b(?:at|for|by) (\d{1,2})(?:[:.](\d{2}))?(?: ?(a\.?m\.?|p\.?m\.?))?(?: o'?clock)?(?=\W|$)", re.I)


def when(text: str, now: dt.datetime) -> tuple[dt.datetime, str] | None:
    """Return (moment, text without the time), or None if the text names no time."""
    spans = list(_SPAN.finditer(text))
    if spans:
        total = dt.timedelta()
        for m in spans:
            number = float(_WORDS.get(m.group(1).lower(), 0) or (m.group(1) if m.group(1)[0].isdigit() else 0))
            total += dt.timedelta(**{m.group(2).lower() + "s": number + (0.5 if m.group(3) else 0)})
        rest = text[: spans[0].start()] + text[spans[-1].end() :]
        return now + total, re.sub(r"\b(in|for|after)\s*$|\b(in|for|after)\s+(?=to\b|that\b)", "", rest.strip()).strip()
    if m := _CLOCK.search(text):
        hour, minute, half = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower().replace(".", "")
        if hour > 23 or minute > 59:
            return None
        hour = hour % 12 + (12 if half == "pm" else 0) if half else hour
        tomorrow = bool(re.search(r"\btomorrow\b", text, re.I))
        moment = now.replace(hour=hour, minute=minute, second=0, microsecond=0) + dt.timedelta(days=tomorrow)
        if moment <= now and not half and hour < 12 and not tomorrow:  # "at 5" said at 3 pm
            moment += dt.timedelta(hours=12)
        if moment <= now:
            moment += dt.timedelta(days=1)
        rest = re.sub(r"\b(tomorrow|today|tonight)\b", "", text[: m.start()] + text[m.end() :], flags=re.I)
        return moment, re.sub(r"\s+", " ", rest).strip()
    return None


def spoken(moment: dt.datetime, now: dt.datetime) -> str:
    seconds = round((moment - now).total_seconds())
    if seconds < 90:
        return f"in {seconds} seconds"
    if seconds <= 3600:
        return f"in {round(seconds / 60)} minutes"
    day = "" if moment.date() == now.date() else "tomorrow " if (moment.date() - now.date()).days == 1 else f"on {moment:%A} "
    return f"{day}at {moment:%H:%M}"


class Reminders:
    def __init__(self, announce: Callable[[Callable[[], str]], None], store: Store | None = None):
        self._announce, self._store = announce, store or Store("reminders", [])
        self._wake, self._stop = threading.Event(), False

    def start(self) -> None:
        threading.Thread(target=self._watch, name="reminders", daemon=True).start()

    def stop(self) -> None:
        self._stop = True
        self._wake.set()

    def _watch(self) -> None:
        while not self._stop:
            now, left = dt.datetime.now(), []
            for item in self._store.value:
                due = dt.datetime.fromisoformat(item["at"])
                if due > now:
                    left.append(item)
                    continue
                late = (now - due).total_seconds() > 60
                line = (f"Your timer for {item['what']} is done, sir." if item["timer"] else f"Sir, a reminder: {item['what']}.")
                if late:
                    line = f"While I was away, sir, at {due:%H:%M} you wanted a reminder: {item['what']}."
                self._announce(lambda line=line: line)
            if len(left) != len(self._store.value):
                self._store.set(left)
            # Sleep until the next one is due. At most a minute, because the clock jumps when the PC wakes up
            due = min((dt.datetime.fromisoformat(i["at"]) for i in self._store.value), default=None)
            self._wake.wait(min(60, max(0.05, (due - dt.datetime.now()).total_seconds())) if due else None)
            self._wake.clear()

    def add(self, request: str) -> str:
        """request is the whole wish, such as 'in 20 minutes to check the oven'."""
        now = dt.datetime.now()
        timer = bool(re.search(r"\btimer\b", request, re.I))
        found = when(request, now)
        if not found:
            raise ToolError("When should I remind you? Say it with the time, such as in 20 minutes, or at 5 pm.")
        moment, what = found
        if moment <= now:
            raise ToolError("That time makes no sense to me, sir.")
        if timer:
            minutes = (moment - now).total_seconds() / 60
            what = f"{minutes:g} minutes" if minutes >= 1.5 else f"{round(minutes * 60)} seconds"
        else:
            what = re.sub(r"^(?:remind me |to |that |about )+", "", what, flags=re.I).strip(" ,.") or "it is time"
            what = re.sub(r"\bmy\b", "your", re.sub(r"\bI\b", "you", what), flags=re.I)
        moment_text = spoken(moment, now)
        self._store.set([*self._store.value, {"at": moment.isoformat(timespec="seconds"), "what": what, "timer": timer}])
        self._wake.set()
        return f"Timer set, {moment_text.removeprefix('in ')}." if timer else f"I'll remind you {moment_text}: {what}."

    def upcoming(self, limit: int = 3, hours: float | None = None) -> list[str]:
        now = dt.datetime.now()
        items = sorted(self._store.value, key=lambda i: i["at"])
        items = [i for i in items if not hours or dt.datetime.fromisoformat(i["at"]) < now + dt.timedelta(hours=hours)]
        return [f"{i['what']}{' timer' if i['timer'] else ''}, {spoken(dt.datetime.fromisoformat(i['at']), now)}" for i in items[:limit]]

    def tell(self) -> str:
        items = self.upcoming(5)
        return "You have " + "; ".join(items) + "." if items else "You have no reminders."

    def cancel(self, which: str) -> str:
        """which is part of a reminder, 'timer', or 'all'."""
        items, which = self._store.value, which.lower()
        if not items:
            return "There is nothing to cancel."
        if re.search(r"\b(all|every)\b", which) or len(items) == 1:
            gone = items
        elif "timer" in which:
            gone = [i for i in items if i["timer"]]
        else:
            words = set(re.findall(r"\w{3,}", which)) - {"the", "reminder", "about", "cancel"}
            gone = [i for i in items if words & set(re.findall(r"\w{3,}", i["what"].lower()))]
        if not gone:
            raise ToolError("I have no reminder like that.")
        self._store.set([i for i in items if i not in gone])
        return "Cancelled." if len(gone) == 1 else f"Cancelled {len(gone)} of them."
