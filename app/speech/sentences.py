"""Cut a token stream into sentences, so speech can start before the reply is complete."""
import re

_ABBREVIATIONS = ("mr.", "mrs.", "ms.", "dr.", "st.", "e.g.", "i.e.", "etc.", "vs.", "prof.")
_END = re.compile(r"[.!?…]+[\"'”’)]*(?=\s)|\n+")
_SOFT = re.compile(r"[,;:](?=\s)|\s[–—-](?=\s)")


class SentenceSplitter:
    def __init__(self, first_soft_limit: int = 40):
        self._buffer = ""
        self._first = True
        self._limit = first_soft_limit

    def feed(self, text: str) -> list[str]:
        self._buffer += text
        found = []
        while (cut := self._cut()) is not None:
            sentence, self._buffer = self._buffer[:cut].strip(), self._buffer[cut:].lstrip()
            if sentence:
                found.append(sentence)
                self._first = False
        return found

    def flush(self) -> list[str]:
        rest, self._buffer = self._buffer.strip(), ""
        return [rest] if rest else []

    def _cut(self) -> int | None:
        for match in _END.finditer(self._buffer):
            head = self._buffer[: match.end()]
            word = head.split()[-1].lower() if head.split() else ""
            # "the 3. floor" and "Dr. Watson" are not sentence ends
            if word in _ABBREVIATIONS or re.fullmatch(r"\d+\.", word):
                continue
            return match.end()
        if self._first:  # a long opening sentence starts at a comma instead of waiting
            for match in _SOFT.finditer(self._buffer):
                if match.end() >= self._limit:
                    return match.end()
        return None
