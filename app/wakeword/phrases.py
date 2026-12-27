"""Check a wake word against the transcript, and take it off the command."""
import re

_NAME = r"(?:luke|luk|luc|luck|look|louk|lewk|lok|louk|luuk|lug|luka|luca)"
# After "hey", any spelling counts, but "hey, look at this" is ordinary speech
_CALLED = re.compile(
    rf"\b(?:hey|hi|okay|ok|hello|ey|he)[\s,]+{_NAME}\b(?!\s+(?:at|like|what|who|how|here|there|over|out)\b)[\s,.!?]*", re.I)
_NAMED = re.compile(r"(?:^|[.!?]\s+)(?:luke|luk|luc)\b[\s,.!?]*", re.I)

# "Wake up, daddy's home". It has to be the whole sentence, so a line of a song or a film with these words in it does not count
_HOME = re.compile(r"(?:(?:hey|yo|okay|alright|rise and shine|wakey wakey|wake up|wake|honey|guess who|look alive|time to work)\W+)*(?:your |the |big )?(?:daddy|dad|daddie|dady)(?:\W?s| is|\W+has come)? (?:home|back|here)(?: again| now)?"
                   r"(?:\W+(?:wake up|buddy|baby|time to work))?", re.I)
_BACK = re.compile(r"(?:(?:hey|wake up|honey)\W+)*(?:i(?:['’]m| am) (?:home|back)|wake up)(?: again| now)?", re.I)


def arriving(text: str, called: bool) -> bool:
    """The user announces that they are home. Plainer words count only if LUK was called or is awake."""
    said = text.strip(" .!?,…")
    return bool(_HOME.fullmatch(said) or called and _BACK.fullmatch(said))


def after_wake_word(text: str) -> str | None:
    """Return what follows the wake word, '' if nothing does, or None if LUK was not called."""
    match = _CALLED.search(text) or _NAMED.search(text)
    return text[match.end() :].strip() if match else None
