"""Numbers, money, times and signs written out in words, for a voice that reads only what is there."""
import re
from functools import cache

MONEY = {"$": ("dollar", "cent"), "€": ("euro", "cent"), "£": ("pound", "penny"), "₺": ("lira", "kurush")}
SAME = {"lira", "kurush"}  # no plural
UNITS = {"km/h": "kilometres an hour", "km": "kilometres", "kg": "kilograms", "cm": "centimetres", "mm": "millimetres", "ms": "milliseconds",
         "GB": "gigabytes", "MB": "megabytes", "KB": "kilobytes", "TB": "terabytes", "GHz": "gigahertz", "MHz": "megahertz", "Hz": "hertz",
         "°C": "degrees Celsius", "°F": "degrees Fahrenheit", "°": "degrees", "%": "percent"}
ENDINGS = {"py": "pie", "js": "J S", "ts": "T S", "md": "M D", "exe": "E X E", "json": "jason", "html": "H T M L", "css": "C S S", "txt": "text", "pdf": "P D F", "com": "com", "org": "org", "net": "net"}
_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"


@cache
def _speaker():
    from num2words import num2words

    return num2words


def number(text: str) -> str:
    text = text.replace(",", "")
    whole, _, part = text.partition(".")
    if len(whole) > 15 or len(whole) > 1 and whole[0] == "0":
        said = " ".join(_speaker()(int(d)) for d in whole)
    else:
        said = _speaker()(int(whole)).replace(",", "")
    return said + (" point " + " ".join(_speaker()(int(d)) for d in part) if part else "")


def _many(count: str, name: str) -> str:
    if count.replace(",", "") == "1" or name in SAME:
        return name
    return "pence" if name == "penny" else name + "s"


def _money(sign: str, amount: str, size: str | None = None) -> str:
    big, small = MONEY[sign]
    if size:
        return f"{number(amount)} {size} {_many('2', big)}"
    whole, _, part = amount.partition(".")
    if len(part) != 2:
        return f"{number(amount)} {_many(amount, big)}"
    said = f"{number(whole)} {_many(whole, big)}"
    return said if part == "00" else f"{said} and {number(str(int(part)))} {_many(str(int(part)), small)}"


def _time(m: re.Match) -> str:
    hour, minute = int(m["h"]), int(m["m"])
    if hour > 24 or minute > 59:
        return m[0]
    half = f" {m['half'][0].upper()} M" if m["half"] else ""
    if minute:
        return f"{number(str(hour))} {'oh ' if minute < 10 else ''}{number(str(minute))}{half}"
    return number(str(hour)) + (half or (" o'clock" if 0 < hour <= 12 else " hundred hours"))


def _year(m: re.Match) -> str:
    return _speaker()(int(m[0]), to="year").replace(",", "")


def spell(text: str) -> str:
    text = re.sub(r"(?<=[ap]\.m\.)$", ".", text.strip())  # the dot of "a.m." also ended the sentence
    text = text.replace("—", ", ").replace("–", ", ").replace("…", ". ")
    signs = "".join(MONEY)
    text = re.sub(rf"([{signs}])\s?({_NUMBER})(?:\s(thousand|million|billion|trillion)\b)?", lambda m: _money(m[1], m[2], m[3]), text)
    text = re.sub(rf"({_NUMBER})\s?([{signs}])", lambda m: _money(m[2], m[1]), text)
    text = re.sub(r"\b(?P<h>\d{1,2}):(?P<m>\d{2})(?![\d:])(?:\s?(?P<half>[ap](?:\.m\.|m\b)))?", _time, text, flags=re.I)
    text = re.sub(r"\b(\d{1,2})\s?([ap])(?:\.m\.|m\b)", lambda m: f"{number(m[1])} {m[2].upper()} M", text, flags=re.I)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", lambda m: _speaker()(int(m[1]), to="ordinal"), text)
    text = re.sub(rf"(?<![\w.])-(?=\d)", "minus ", text)
    text = re.sub(rf"(?<![\w.])({_NUMBER})\s?({'|'.join(map(re.escape, UNITS))})(?!\w)", lambda m: f"{number(m[1])} {UNITS[m[2]][:-1] if m[1] == '1' and UNITS[m[2]].endswith('s') and ' ' not in UNITS[m[2]] else UNITS[m[2]]}", text)
    text = re.sub(rf"\b([\w-]+)\.({'|'.join(ENDINGS)})\b", lambda m: f"{m[1].replace('_', ' ').lower() if m[1].isupper() else m[1].replace('_', ' ')} dot {ENDINGS[m[2]]}", text)
    text = re.sub(r"\b\d+(?:\.\d+){2,}\b", lambda m: " point ".join(number(p) for p in m[0].split(".")), text)  # versions
    text = re.sub(r"\b([A-Z]{2,3})/([A-Z]{2,3})\b", lambda m: " ".join(m[1] + m[2]), text)  # AC/DC
    text = re.sub(r"(?<![\w.,])(?:1[1-9]|20)\d\d(?![\w%]|[.,]\d)", _year, text)
    text = re.sub(rf"(?<!\w)(?:{_NUMBER})(?!\w)", lambda m: number(m[0]), text)
    text = text.replace(" & ", " and ").replace("%", " percent").replace("+", " plus ").replace("=", " equals ")
    return re.sub(r"\s+", " ", text).strip()
