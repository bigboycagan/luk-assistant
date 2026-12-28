"""What LUK does when the user says "surprise me": something small that fits the hour, another one each time, and never anything that has to be undone."""
import json
import logging
import math
import os
import random
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import httpx

from app.memory.store import FOLDER, Store
from app.tools.base import ToolError

log = logging.getLogger("luk")
PAGES = Path(__file__).parent / "surprises"


def _apart(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Kilometres over the ground."""
    a, b, c, d = map(math.radians, (lat1, lon1, lat2, lon2))
    return 6371 * 2 * math.asin(math.sqrt(math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2))


class Surprise:
    def __init__(self, home: Callable[[], dict], play: Callable[[], str] | None = None, store: Store | None = None, show: Callable[[str], object] = os.startfile):
        """home gives the city of the user, play starts music that they like."""
        self._home, self._play, self._store, self._show = home, play, store or Store("surprises", []), show

    def _choices(self, hour: int) -> list[str]:
        """The kinds that fit now, the best first; what came lately goes to the end."""
        night = hour >= 19 or hour < 6
        kinds = {"sky": (3 if night else 1) if self._home() else 0, "painting": 1.5, "day": 1.5, "station": 1.5 if self._home() else 0, "music": 0 if not self._play or hour < 9 or hour >= 23 else 1}
        ordered = sorted((k for k, w in kinds.items() if w), key=lambda k: -random.random() ** (1 / kinds[k]))
        lately = self._store.value[-(len(ordered) - 1):] if len(ordered) > 1 else []
        return [k for k in ordered if k not in lately] + sorted((k for k in ordered if k in lately), key=lately.index)

    def me(self) -> str:
        for kind in self._choices(datetime.now().hour):
            try:
                said = getattr(self, f"_{kind}")()
            except (ToolError, httpx.HTTPError, OSError, ValueError, KeyError, IndexError, TypeError) as error:
                log.info("surprise %s: %r", kind, error)
                continue
            self._store.set([*[k for k in self._store.value if k != kind], kind][-10:])
            return said
        raise ToolError("My best ideas need the internet, sir, and it is not answering.")

    def _page(self, name: str, about: dict) -> None:
        text = (PAGES / f"{name}.html").read_text(encoding="utf-8").replace("/*ABOUT*/{}", json.dumps(about).replace("<", "\\u003c"))
        FOLDER.mkdir(parents=True, exist_ok=True)
        target = FOLDER / f"surprise_{name}.html"
        target.write_text(text, encoding="utf-8")
        self._show(str(target))

    def _sky(self) -> str:
        home = self._home()
        self._page("sky", {"city": home["name"], "lat": home["latitude"], "lon": home["longitude"]})
        return f"This is the sky over {home['name']} at this very moment, sir, without the clouds and the street lights."

    def _painting(self) -> str:
        self._page("painting", {"seed": int(time.time())})
        return "I've painted you something, sir. Nobody has seen this one before, and it follows your mouse."

    def _day(self) -> str:
        now = datetime.now()
        found = httpx.get(f"https://byabbe.se/on-this-day/{now.month}/{now.day}/events.json", timeout=6, follow_redirects=True).raise_for_status().json()["events"]
        event = random.choice([e for e in found if 30 < len(e["description"]) < 230 and e["year"].isdigit() and int(e["year"]) > 1700])
        return f"On this day in {event['year']}: {event['description'].strip().rstrip('.')}."

    def _station(self) -> str:
        now, home = httpx.get("https://api.wheretheiss.at/v1/satellites/25544", timeout=6).raise_for_status().json(), self._home()
        far = _apart(home["latitude"], home["longitude"], now["latitude"], now["longitude"])
        return f"Right now, people are flying {round(now['altitude'])} kilometres above the Earth at {round(now['velocity'], -2):.0f} kilometres per hour, sir. The space station is {round(far, -1):.0f} kilometres from you."

    def _music(self) -> str:
        self._play()
        return "Something you like, sir. I won't say what comes first."
