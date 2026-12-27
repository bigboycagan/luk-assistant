"""Nothing risky runs without a yes. The gate holds one waiting action and lets it lapse."""
import re
import time
from collections.abc import Callable
from dataclasses import dataclass

_YES = re.compile(
    r"^(yes|yeah|yep|confirm|confirmed|go ahead|do it|sure|please do|proceed)( (sir|luke?|please|do it|go ahead|confirm|open it))*$")


_NO = re.compile(r"\b(no|nope|don't|do not|cancel|stop|never ?mind|wait)\b")


@dataclass
class Pending:
    question: str
    action: Callable[[], str]
    expires: float


class PermissionGate:
    def __init__(self, seconds: float = 25):
        self._seconds = seconds
        self._pending: Pending | None = None

    @property
    def pending(self) -> Pending | None:
        if self._pending and time.monotonic() > self._pending.expires:
            self._pending = None
        return self._pending

    def ask(self, question: str, action: Callable[[], str]) -> str:
        self._pending = Pending(question, action, time.monotonic() + self._seconds)
        return question

    def extend(self) -> None:
        """Start the countdown once the question has been spoken, not when it was written."""
        if self._pending:
            self._pending.expires = time.monotonic() + self._seconds

    def take(self) -> Pending | None:
        pending, self._pending = self.pending, None
        return pending

    @staticmethod
    def read(text: str) -> bool | None:
        """True for a clear yes, False for a no, None for anything else."""
        plain = re.sub(r"[^\w\s']", " ", text.lower())
        plain = re.sub(r"\s+", " ", plain).strip()
        if _NO.search(plain):
            return False
        return True if _YES.match(plain) else None
