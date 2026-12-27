"""Names and forms of address that LUK does not use: God's, however they are spelled."""
import re
import unicodedata

_LOOKS = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i", "|": "l", "€": "e", "ı": "i"})
_OWN = r"(?:i?m|in|i?miz|u?m|umuz|lar|ler|larim|lerim|cigim|cim|cik)?"  # my, our, dear
_HOLY = re.compile(rf"(?:al+ah|tan?ri|tanri|tanrica|ilah|ilahe|rab+|rab+i|huda|mevla|yaradan|yaratici|peygamber|resulul+ah|hal+ik){_OWN}"
                   r"|gods?|godess|goddess|demigod|deity|al+mighty|jesus|christ|messiah|yahweh|jehovah|jahve|prophet|lordgod|mygod|ohmygod|omygod|omg|yourholiness|holyfather|holyspirit|thecreator|mycreator")


def _bare(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.replace("İ", "i")).lower().translate(_LOOKS)
    return "".join(c for c in text if not unicodedata.combining(c))


def holy(text: str) -> bool:
    """Whole words only, so Abdullah and Godfrey are fine. "A l l a h", "All4h" and "goood" are not."""
    text = _bare(text)
    words = re.findall(r"[^\W\d_]+", text)
    joined, run = [], ""
    for word in [*words, "--"]:  # letters on their own belong together
        if len(word) == 1:
            run += word
            continue
        joined, run = [*joined, run], ""
    marks = [re.sub(r"[^a-z]", "", part) for part in text.split()]  # al.lah, g-o-d
    tries = {*words, *joined, *marks, "".join(words)}
    tries |= {re.sub(r"(.)\1+", r"\1", w) for w in tries}
    return any(w and _HOLY.fullmatch(w) for w in tries)
