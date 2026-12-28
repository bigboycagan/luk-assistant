"""Where Focus has been and what it did there, so that "go back two steps", "the one you just closed" and "did that work" have an answer.
It is kept in memory only, and forgotten when LUK closes."""
import os
import re
import time
from collections import deque
from dataclasses import dataclass, field

BROWSERS = {"zen", "chrome", "msedge", "firefox", "brave", "opera", "vivaldi"}
_NUMBERS = {"one": 1, "a": 1, "two": 2, "a couple": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_STEP, _TO, _AGO = r"(?:steps?|pages?|windows?|places?|things?|apps?|sites?)", r"(?:go|get|take|bring|move|switch|jump|return|back|open|show)", r"(?:ago|before(?: that| this)?|earlier|back)"
_PLACE = r"(?:window|page|app|program|site|screen|one|place|thing)"
_WORDS: list[tuple[str, str]] = [
    (rf"(?:go |get |take me |bring me |move )?back (?:by )?(?P<n>NUMBER) {_STEP}", "back"),
    (rf"{_TO}\b.{{0,40}}? (?P<n>NUMBER) (?:{_STEP} )?{_AGO}", "back"),
    (rf"(?:(?:go|switch|take me|bring me|get|return) )?(?:back )?to (?:the )?(?:previous|last|other) {_PLACE}(?: (?:again|you opened|i was (?:in|on)))?|(?:the )?(?:previous|other) (?:window|app|program|one)|(?:go |take me )?back to where (?:i|we) (?:was|were)(?: before)?", "previous"),
    (r"(?:re-?open|open|bring back|restore|get back) (?:the |that |what )?.{0,20}\b(?:you|i) (?:have )?(?:just )?closed(?: just now)?(?: (?:again|back))?|(?:re-?open|bring back) (?:the )?(?:last )?closed (?:window|app|one)|undo (?:the |that )?clos(?:e|ing)", "reopen"),
    (r"what (?:did|have) you (?:just )?(?:do|done) (?P<n>NUMBER) (?:steps? |things? )?(?:ago|before|earlier)", "did"),
    (r"what (?:have you|did you) (?:do|done|been doing)(?: here)? (?:so far|until now|up to now|today)", "all"),
    (r"what (?:did|have) you (?:just )?(?:do|done)(?: (?:just now|last|now|there|before))?|what was (?:that|your last step)", "last"),
    (r"(?:did|has) (?:it|that|this) (?:work(?:ed)?|open(?:ed)?|happen(?:ed)?|go through|change (?:anything|something))(?: now)?|is it (?:open|done)(?: now)?|did you (?:do|click|open|press) (?:it|that)", "worked"),
    (rf"close the other {_PLACE}", "close other"),
]
_NUMBER = "(?:" + "|".join(sorted(_NUMBERS, key=len, reverse=True)) + r"|\d)"
_KNOWN = [(re.compile(words.replace("NUMBER", _NUMBER)), what) for words, what in _WORDS]
_MORE_PAGES = re.compile(r" and \d+ more pages? - .*$")
_NOT = re.compile(r"^(?:I (?:can't|see no|couldn't|need|don't|leave|tried)|Nothing|That (?:window is gone|did not)|Another window|Click (?:the|where))|see no change", re.I)  # so begins what a tool says if it did nothing
_PAST = {"open_app": "opened", "open_website": "opened", "open_file": "opened", "open_favourite": "opened", "search_web": "searched for", "search_in_browser": "searched for", "click": "clicked", "type_text": "typed", "press_key": "pressed",
         "scroll": "scrolled", "close_window": "closed", "play_online": "played", "play_music": "played", "point_at": "showed you", "window": "went to", "back_to": "went back to", "reopen": "opened again", "find_file": "looked for", "show_text": "wrote on the screen"}


def page_title(title: str, program: str) -> str:
    """The title of a browser's window without the browser in it: "Soup and 2 more pages - Work - Microsoft Edge" is the page Soup."""
    if re.sub(r"\.exe$", "", os.path.basename(program), flags=re.I).lower() not in BROWSERS:
        return title
    title = _MORE_PAGES.sub("", title)
    title = re.sub(r"\s-\s[^-]{1,30}(?=\s-\sMicrosoft\W* Edge$)", "", title)  # the profile
    return re.sub(r"\s[-\u2013\u2014]\s[^-\u2013\u2014]*\b(?:Edge|Chrome|Firefox|Brave|Opera|Vivaldi|Zen)\b[^-\u2013\u2014]*$", "", title)


@dataclass
class Place:
    """A window, and in a browser one page in it."""

    handle: int
    title: str = ""
    program: str = ""  # its path
    address: str = ""
    opened: tuple[str, dict] | None = None  # the step that led here
    waits: bool = False  # it was still opening when Focus looked last

    @property
    def name(self) -> str:
        return re.sub(r"\.exe$", "", os.path.basename(self.program), flags=re.I)

    @property
    def browses(self) -> bool:
        return self.name.lower() in BROWSERS or bool(self.address)

    def called(self) -> str:
        """In words, for the user and the model. An address is told without what may be private in it."""
        if not self.title and self.opened:
            return str(next(iter(self.opened[1].values()), "that"))[:60]
        title = re.sub(r"^\(\d+\) ", "", self.title)[:60]
        if self.browses:
            return title
        return title if self.name.lower() in ("", "applicationframehost", "explorer", "javaw", "python", "pythonw") else self.name[:1].upper() + self.name[1:]

    def same(self, other: "Place") -> bool:
        if self.handle != other.handle:
            return False
        if not (self.browses or other.browses):
            return True
        if self.address and other.address:
            return self.address.split("#")[0] == other.address.split("#")[0]
        plain = lambda t: re.sub(r"^\(\d+\) ", "", t)  # noqa: E731 - the number of new messages
        return plain(self.title) == plain(other.title)


@dataclass
class Did:
    """One step, and what came of it."""

    name: str
    what: str
    line: str
    before: Place | None  # where the user was then
    at: float = field(default_factory=time.monotonic)

    @property
    def failed(self) -> bool:
        return bool(_NOT.search(self.line))

    def told(self) -> str:
        done = _PAST.get(self.name, self.name.replace("_", " ") + ":" if self.what else self.name.replace("_", " "))
        return f"{'tried: ' if self.failed else ''}{done} {self.what[:60]}".strip()


def route(text: str) -> tuple[str, int] | None:
    """(what is asked, how many steps) for words, clean and small, that are about earlier steps."""
    if len(text.split()) > 14:
        return None
    for words, what in _KNOWN:
        if m := words.fullmatch(text):
            said = m.groupdict().get("n")
            return what, int(said) if said and said.isdigit() else _NUMBERS.get(said or "", 1)
    return None


class Trail:
    def __init__(self):
        self.places: list[Place] = []
        self.at = -1  # where in it the user is. Going back moves this and forgets nothing
        self._came = -1  # and where they were just before
        self.steps: deque[Did] = deque(maxlen=20)
        self.closed: list[Place] = []

    @property
    def here(self) -> Place | None:
        return self.places[self.at] if self.places else None

    def see(self, now: Place | None) -> None:
        """This is in front now."""
        if not now or not now.handle:
            return
        here = self.here
        if here and here.waits:
            before = self.places[self.at - 1] if self.at else None
            if before and now.same(before):
                return  # it is still opening
            now.opened, self.places[self.at] = here.opened, now
            return
        if here and now.same(here):
            here.title, here.address = now.title or here.title, now.address or here.address
            return
        self._add(now)

    def _add(self, place: Place) -> None:
        self._came = self.at
        self.places.append(place)
        if len(self.places) > 30:
            del self.places[0]
            self._came -= 1
        self.at = len(self.places) - 1

    def opening(self, step: tuple[str, dict]) -> None:
        """Focus has just opened something. What it looks like is known when it is there."""
        self._add(Place(0, opened=step, waits=True))

    def back(self, steps: int) -> int | None:
        """The place so many steps before this one."""
        return self.at - steps if 0 <= self.at - steps < len(self.places) else None

    def previous(self) -> int | None:
        """Where the user was before they came here."""
        for at in (self._came, self.at - 1):
            if 0 <= at < len(self.places) and at != self.at:
                return at
        return None

    def moved(self, at: int) -> None:
        self._came, self.at = self.at, at

    def list(self, most: int = 7) -> list[int]:
        """The last places, each once and the newest at the end."""
        found: list[int] = []
        for at in range(len(self.places) - 1, -1, -1):
            one = self.places[at]
            if at == self.at or not any(one.same(self.places[f]) and one.called() == self.places[f].called() for f in found) and not (self.here and one.same(self.here)):
                found.append(at)
        return sorted(found[:most])

    def left_by_opening(self, now: Place | None) -> bool:
        """The last thing that happened is that Focus opened this place, so "back" leads to the one before it and not one page back."""
        here = self.here
        last = next((s for s in reversed(self.steps) if s.name not in ("scroll", "arrange", "point_at")), None)
        return bool(self.at > 0 and here and now and last and last.name in ("open_app", "open_website", "open_favourite", "search_web", "search_in_browser", "window", "back_to") and (here.waits or now.same(here)))

    # In words

    def did(self, steps: int = 1) -> str:
        """The last steps, the oldest first. 0 for all that are remembered."""
        some = list(self.steps)[-(steps or 6):]
        if not some:
            return "I have not done anything yet."
        told = [s.told() for s in some]
        if steps == 1:
            return f"I just {told[0]}."
        first = f"{steps} steps ago I {told[0]}" if steps and len(some) == steps else f"First I {told[0]}"
        return f"{first}{''.join(f', then I {t}' for t in told[1:])}."

    def worked(self, now: Place | None) -> str:
        last = self.steps[-1] if self.steps else None
        if not last:
            return "I have not done anything yet."
        if now and last.before and not now.same(last.before):
            return f"Yes. You are in {now.called()} now."
        if last.failed:
            return f"No. {last.line}"
        if last.name.startswith("open_") or last.name.startswith("search_"):
            if now and last.what and last.what.lower().split(".")[0] in f"{now.called()} {now.address}".lower():
                return f"Yes. You are in {now.called()}."
            return f"I don't see it yet. You are still in {now.called()}." if now else "I don't see it yet."
        return f"Yes, as far as I can see. I {last.told()}."
