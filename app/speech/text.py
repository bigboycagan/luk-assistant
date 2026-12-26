"""Text made ready for the voices."""
import re

MAX_CHARS = 280  # Kokoro accepts at most 510 phonemes per call


def split_long(text: str, limit: int = MAX_CHARS) -> list[str]:
    """Break text above the limit at a comma, else at a space."""
    parts = []
    while len(text) > limit:
        cut = max(text.rfind(", ", 0, limit), text.rfind("; ", 0, limit))
        if cut < limit // 3:
            cut = text.rfind(" ", 0, limit)
        cut = cut + 1 if cut > 0 else limit
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    return parts + [text] if text else parts


def clean_for_speech(text: str) -> str:
    """Drop markdown, links and emoji, which should not be read aloud."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_`#>|~]+", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", text)
    text = re.sub(r"\bLUK\b", "Luke", text)  # otherwise it is spelled out
    return re.sub(r"\s+", " ", text).strip()
