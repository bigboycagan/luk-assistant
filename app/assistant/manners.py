"""LUK's own lines: what LUK says when called, greeting or leaving. Written per situation, so nothing sounds like a recording."""
import datetime as dt
import random
from collections import deque

from app.memory.store import Store

# Each pool fits one situation.
LINES: dict[str, dict[str, list[str]]] = {
    "en": {
        "called": ["Yes, sir?", "At your service.", "I'm listening.", "Right here, sir.", "Go ahead.", "Sir?", "I'm all ears.", "Yes?", "Present, sir.",
                   "Listening, sir.", "What do you need?", "Say the word."],
        "clap": ["You called?", "Yes, sir?", "At your service.", "Right here, sir.", "I'm listening.", "Sir?", "You have my attention.", "Standing by, sir.",
                 "Go ahead, sir.", "Here, as ever."],
        "clap_witty": ["Applause? I haven't done anything yet.", "Too kind, sir. And the actual request?", "I do have a name, but this works as well.",
                       "One would think I had finished a concert.", "Very theatrical, sir. I approve.", "I heard you the first clap. The second was for style, I presume.",
                       "An ovation, and it isn't even noon somewhere.", "Do save some of that for when I succeed.", "You clap, I appear. It's a fair arrangement.",
                       "The butler's bell has come a long way."],
        "clap_night": ["Still up, sir?", "Quietly, sir. The rest of the house may be asleep.", "The night shift is listening.", "At this hour, sir? Go on, then.",
                       "I don't sleep. You, on the other hand, might consider it."],
        "clap_again": ["Still here, sir.", "I haven't gone anywhere.", "Yes, sir? Again?", "Back so soon.", "Twice in one minute. I'm flattered."],
        "clap_busy": ["I'm still at work on that program, sir, but go ahead.", "One hand on your program, the other free. Yes?"],
        "clap_hot": ["Listening, sir. The graphics card is running rather warm, incidentally.", "Yes, sir? It's getting warm in here, by the way."],
        "entrance": ["Everything is in order. What shall we do first?", "A pleasure to have you back.", "All systems are ready when you are.",
                     "I was beginning to wonder.", "The place was too quiet without you.", "Shall we get to work?", "Whenever you're ready, sir.",
                     "I've kept everything exactly as you left it."],
        "welcome": ["Welcome back, sir.", "Good to have you back.", "There you are, sir.", "Welcome back. Nothing caught fire in the meantime."],
        "goodbye": ["Going offline, sir.", "Very well. I'll see myself out.", "Shutting myself down. Until next time, sir.", "Offline, then. Take care, sir."],
        "loading": ["One moment, sir. I'm still waking up.", "Nearly there, sir. The clever part of me is still loading."],
        "stopped": ["You've taken the mouse, sir, so I'll stop there."],
    },
}
_PARTS = {"en": ("Good morning, sir.", "Good afternoon, sir.", "Good evening, sir.")}
FIXED = {lang: sorted({line for pool in pools.values() for line in pool} | set(_PARTS[lang])) for lang, pools in LINES.items()}


def part_of_day(lang: str, now: dt.datetime | None = None) -> str:
    hour = (now or dt.datetime.now()).hour
    return _PARTS[lang][0 if 5 <= hour < 12 else 1 if 12 <= hour < 18 else 2]


class Manners:
    """Picks a line for the situation and avoids the last ones, also after a restart."""

    def __init__(self, store: Store | None = None, chance: random.Random | None = None):
        self._store, self._chance = store or Store("recent_lines", []), chance or random.Random()
        self._recent = deque(self._store.value, maxlen=14)

    def say(self, pool: str, lang: str) -> str:
        lines = LINES[lang][pool]
        fresh = [line for line in lines if line not in self._recent] or [line for line in lines if line != (self._recent[-1] if self._recent else "")] or lines
        line = self._chance.choice(fresh)
        self._recent.append(line)
        self._store.set(list(self._recent))
        return line

    def answer_clap(self, lang: str, since_last: float, busy: bool, hot: bool, now: dt.datetime | None = None) -> str:
        """since_last is the time in seconds since LUK last answered a clap."""
        hour, dice = (now or dt.datetime.now()).hour, self._chance.random()
        if busy:
            return self.say("clap_busy", lang)
        if since_last < 60:
            return self.say("clap_again", lang)
        if hot and dice < 0.4:
            return self.say("clap_hot", lang)
        if hour < 5 and dice < 0.6:
            return self.say("clap_night", lang)
        return self.say("clap_witty" if dice < 0.35 else "clap", lang)
