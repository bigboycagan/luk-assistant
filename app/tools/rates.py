"""What one currency is worth in another, from the daily rates of the European Central Bank. Free, without an account. Only the two currencies are sent."""
import datetime as dt
import re

import httpx

from app.tools.base import ToolError

_NAMES = {"USD": r"(?:us |american )?dollars?|usd", "EUR": r"euros?|eur", "GBP": r"(?:british )?pounds?|sterling|gbp", "TRY": r"(?:turkish )?liras?",
          "JPY": r"(?:japanese )?yen|jpy", "CHF": r"swiss francs?|chf", "CAD": r"canadian dollars?|cad", "CNY": r"yuan\w*|cny"}
_SPOKEN = {"USD": "dollar", "EUR": "euro", "GBP": "pound", "TRY": "lira", "JPY": "yen", "CHF": "Swiss franc", "CAD": "Canadian dollar", "CNY": "yuan"}


def asked(text: str) -> dict | None:
    """The currencies and the amount in 'how much is 50 dollars in lira'."""
    small = text.lower().strip(" .!?")
    if len(small) > 80 or not re.search(r"\b(?:how much|how many|worth|rate|exchange|convert|what(?:'s| is))\b", small):
        return None
    found = {}
    for code in ("CAD", *[c for c in _NAMES if c != "CAD"]):
        if (m := re.search(rf"(?<!\w)(?:{_NAMES[code]})(?!\w)", small)) and not any(a <= m.start() < b for a, b in found.values()):
            found[code] = m.span()
    if not found or (found.keys() == {"GBP"} and not re.search(r"rate|sterling|exchange", small)) or (len(found) == 1 and "TRY" in found):
        return None
    if len(found) == 1 and not re.search(r"\b(?:rate|exchange)\b", small) and not re.search(r"worth", small):
        return None
    codes = sorted(found, key=lambda c: found[c])
    number = re.search(r"(\d+(?:[.,]\d+)*)", small)
    beside = number and next((c for c in codes if 0 <= found[c][0] - number.end() <= 1 or 0 <= number.start() - found[c][1] <= 1), "")
    if beside and len(codes) > 1:  # "how much lira is 100 dollars": the amount belongs to the word beside it
        codes = [beside, *(c for c in codes if c != beside)]
    elif re.search(r"how many", small) and len(codes) > 1:  # "how many lira is a dollar" asks for the first in terms of the second
        codes = [codes[1], codes[0]]
    return {"amount": plain(number[1]) if number else "1", "of": codes[0], "into": codes[1] if len(codes) > 1 else "TRY"}


def plain(number: str) -> str:
    """1,000 and 1.000 are a thousand, 1.500,50 is 1500.50 and 1,5 is 1.5."""
    number = re.sub(r"[.,](?=\d{3}(?:\D|$))", "", number.strip()) if not re.match(r"0[.,]", number.strip()) else number.strip()
    return number.replace(",", ".")


def tell(amount: str = "1", of: str = "USD", into: str = "TRY") -> str:
    of, into = (next((c for c, words in _NAMES.items() if re.fullmatch(f"(?:{words})", w.strip().lower())), w.strip().upper()) for w in (of, into))
    if of == into or not all(re.fullmatch(r"[A-Z]{3}", c) for c in (of, into)):
        raise ToolError("Tell me two different currencies, sir.")
    try:
        many = float(plain(str(amount)) or 1)
        data = httpx.get("https://api.frankfurter.dev/v1/latest", params={"base": of, "symbols": into}, timeout=6).json()
        rate, day = data["rates"][into], dt.date.fromisoformat(data["date"])
    except (httpx.HTTPError, ValueError, KeyError) as error:
        raise ToolError("I can't get the exchange rates at the moment, sir.") from error
    total = many * rate
    worth = f"{total:,.2f}" if total < 1000 else f"{total:,.0f}"
    one, other = _SPOKEN.get(of, of), _SPOKEN.get(into, into)
    old = "" if (dt.date.today() - day).days < 2 else f", at the rate of {day:%A}" if (dt.date.today() - day).days < 7 else f", at the rate of {day.day} {day:%B}"
    start = f"One {one} is" if many == 1 else f"{many:g} {one if one in ('yen', 'yuan', 'lira') else one + 's'} are"
    return f"{start} {worth} {other}{'' if other in ('yen', 'yuan', 'lira') else 's'}{old}, sir."
