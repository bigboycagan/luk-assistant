"""Check a wake word against the transcript, and take it off the command."""
import re

_NAME = r"(?:luke|luk|luc|luck|look|louk|lewk|lok|louk|luuk|lug|luka|luca)"
# After "hey", any spelling counts, but "hey, look at this" is ordinary speech
_CALLED = re.compile(
    rf"\b(?:hey|hi|okay|ok|hello|ey|he)[\s,]+{_NAME}\b(?!\s+(?:at|like|what|who|how|here|there|over|out)\b)[\s,.!?]*", re.I)
_NAMED = re.compile(r"(?:^|[.!?]\s+)(?:luke|luk|luc)\b[\s,.!?]*", re.I)


def after_wake_word(text: str) -> str | None:
    """Return what follows the wake word, '' if nothing does, or None if LUK was not called."""
    match = _CALLED.search(text) or _NAMED.search(text)
    return text[match.end() :].strip() if match else None
