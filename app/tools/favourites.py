"""The user's own shortcuts: a series or a page with its link, opened by name."""
import difflib
import logging
import re
import webbrowser
from collections.abc import Callable
from urllib.parse import urlparse

from app.tools.base import ToolError

log = logging.getLogger("luk")
# Words that ask for it. Questions about the show have none of them
_ASKS = re.compile(r"\b(?:watch|open|start|play|put on|continue|resume|go to|launch|see|show me|in the mood for)\b", re.I)
_NOT = re.compile(r"\b(?:don't|do not|never|close|stop|pause|remind|remember|search|google|who|when|why|how many)\b", re.I)
_CLOSE = 0.78  # how alike the heard name has to be: Whisper writes "Hawaii met your mother" too


def _plain(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def valid(link: str) -> bool:
    address = urlparse(link.strip())
    return address.scheme in ("http", "https") and "." in address.netloc


class Favourites:
    def __init__(self, links: Callable[[], dict[str, str]]):
        self._links = links

    def spoken(self, text: str) -> str | None:
        """The favourite that this sentence asks for."""
        words = _plain(text)
        for name in self._links():
            wanted = _plain(name)
            size, best, at = len(wanted), 0.0, 0
            for length in range(max(1, size - 1), size + 2):
                for start in range(len(words) - length + 1):
                    score = difflib.SequenceMatcher(None, "".join(wanted), "".join(words[start : start + length]), autojunk=False).ratio()
                    if score > best:
                        best, at, span = score, start, length
            initials = "".join(w[0] for w in wanted)
            if best < _CLOSE and size >= 3 and initials in words:
                best, at, span = 1.0, words.index(initials), 1
            if best >= _CLOSE:
                rest = " ".join(words[:at] + words[at + span :])
                if not _NOT.search(rest) and (_ASKS.search(rest) or not rest):
                    return name
        return None

    def open(self, name: str) -> str:
        links = self._links()
        found = name if name in links else next(iter(difflib.get_close_matches(name, links, 1, 0.6)), None)
        if not found:
            raise ToolError(f"I have no link for {name}. You can add one in my settings.")
        if not valid(links[found]):
            raise ToolError(f"The link for {found} is not a web address. Please check it in my settings.")
        webbrowser.open(links[found].strip())
        return f"{found}, sir. Enjoy the show."
