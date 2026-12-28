"""Does Focus know where it is, what it did and whether that worked? The real model on a desktop that exists only here: nothing is opened, clicked or played.
Run: .venv/Scripts/python.exe tests/focus_aware.py [folder of another copy of LUK]"""
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace as S

os.environ["LUK_DATA"] = tempfile.mkdtemp()
root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(root))
sys.stdout.reconfigure(encoding="utf-8")
from app.assistant.watch import idle_seconds  # noqa: E402
from app.configuration.settings import load  # noqa: E402
from app.focus import agent as module  # noqa: E402
from app.focus import finder, place  # noqa: E402
from app.llm.ollama import OllamaChat  # noqa: E402
from app.tools import router  # noqa: E402
from app.tools import screen as real  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402

APPS = {"spotify": ("Spotify", ["Search", "Home", "Liked Songs", "Play"]), "steam": ("Steam", ["Store", "Library", "Community", "Friends"]), "discord": ("Discord", ["Anna", "Bob", "Settings"]),
        "notepad": ("Notepad", ["File", "Edit", "View"]), "calculator": ("Calculator", ["Seven", "Eight", "Equals"])}
PAGES = {"youtube.com": ("YouTube", ["Search", "Cat plays the piano", "How to fix a bicycle", "Lamp made of wood", "Subscriptions"]),
         "github.com": ("GitHub", ["Search", "Repositories", "Issues", "Pull requests", "Profile"]), "wikipedia.org": ("Wikipedia", ["Search", "Istanbul", "Black hole", "Coffee"]),
         "lamps.example": ("Cheap lamps - Lamp Shop", ["Desk lamp", "Floor lamp", "Basket", "Dead button"]), "news.example": ("News of today", ["Weather", "Sport", "Economy"])}


class Desktop:
    def __init__(self):
        self.windows, self.order, self.next, self.did = {}, [], 1, []
        self.expect, self.strayed, self.guess, self.acted, self.effect = 0, False, None, 0.0, ""
        self.mark, self.eyes = lambda what: None, S(watch=lambda s: None, controls=lambda h: None, page=lambda h: self._page_in(h), settle=lambda *a, **k: True)
        self.language = "English"

    def open(self, program, title, items, address=""):
        handle = next((h for h, w in self.windows.items() if w["program"] == program), 0)
        if not handle:
            handle, self.next = self.next, self.next + 1
            self.windows[handle] = {"program": program, "history": []}
        self.windows[handle]["history"].append((title, items, address))
        self.front(handle)

    def front(self, handle):
        if handle not in self.windows:
            return False
        self.order = [handle, *(h for h in self.order if h != handle)]
        return True

    def now(self, handle=0):
        handle = handle or self._front_handle()
        return self.windows[handle]["history"][-1] if handle else ("", [], "")

    def listed(self):
        return [(h, self.now(h)[0], f"C:\\{self.windows[h]['program']}.exe") for h in self.order]

    # What Focus asks of the real screen
    def _front_handle(self):
        return self.order[0] if self.order else 0

    def _page_in(self, handle):
        title, _, address = self.now(handle)
        return (title, f"https://{address}/") if address else ("", "")

    def program_in_front(self):
        return f"{self.windows[self.order[0]]['program']}.exe" if self.order else ""

    def name_front(self):
        return f"You are in {self.program_in_front().split('.')[0].capitalize()}, {self.now()[0]}."

    def spots(self):
        return [real.Spot(n, "button", 100 + 60 * i, 200, True, 50, 20) for i, n in enumerate(self.now()[1])]

    def visible(self, before=0, settle=True):
        if not self.order:
            return "No window is in front, only the desktop."
        title, items, address = self.now()
        called = self.program_in_front().split(".")[0].capitalize()
        self.seen = (self._front_handle(), title, address, list(items))
        lines = [f"The window in front is {called}, titled \"{title}\"."]
        if address:
            lines.append(f"The page that is open in it is \"{title}\" at {address}.")
        others = [f"{self.windows[h]['program'].capitalize()} ({self.now(h)[0]})" for h in self.order[1:]]
        return " ".join([*lines, f"It has: {'; '.join(items)}.", f"Also open: {'; '.join(others)}." if others else ""])

    confirm_click = confirm_key = found_spot = lambda self, *a: None

    # What the tools do
    def act(self, name, a):
        self.did.append((name, a))
        self.effect = "changed"
        value = str(next(iter(a.values()), ""))
        if name == "open_app":
            key = next((k for k in APPS if k in value.lower()), None)
            if key:
                self.open(key, *APPS[key])
                return f"Opening {APPS[key][0]}."
            if re.search("chrome|browser", value, re.I):
                handle = next((h for h, w in self.windows.items() if w["program"] == "chrome"), 0)
                self.front(handle) or self.open("chrome", "New Tab", ["Search"], "")
                return "Opening Chrome."
            return f"I can't find {value}."
        if name in ("open_website", "search_in_browser", "search_web"):
            for handle, window in self.windows.items():  # a page from before
                if value.startswith("http") and (old := next((h for h in window["history"] if h[2] and h[2] == value.split("//")[1].rstrip("/")), None)):
                    window["history"].append(old)
                    self.front(handle)
                    return "Opening the page."
            site = next((p for p in PAGES if p.split(".")[0] in " ".join(map(str, a.values())).lower()), None)
            page = (PAGES[site][0], PAGES[site][1], site) if site and name == "open_website" else (f"{value} - results", [f"{value} one", f"{value} two", f"{value} three"], "search.example")
            self.open("chrome", *page)
            return "Opening the page."
        if name == "click":
            spot = real.best(value, self.spots())
            if not spot and (wish := place.parse(value)).tells and (found := place.rank(wish, self.spots(), (0, 0, 800, 600), lambda: None)):
                spot = found[0][1]
            if not spot:
                return f"I can't see {value} in this window."
            if spot.name == "Dead button":
                self.effect = "nothing"
                return "Clicked Dead button." if not hasattr(module, "Trail") else "I clicked Dead button, but I see no change yet."
            title, _, address = self.now()
            self.windows[self.order[0]]["history"].append((spot.name + (" - " + title.split(" - ")[-1]), ["Play", "Share", "Comments"], address and address.split("/")[0] + "/" + spot.name.replace(" ", "-").lower()))
            return f"Clicked {spot.name}."
        if name == "press_key":
            history = self.windows[self.order[0]]["history"] if self.order else []
            if value == "back" and len(history) > 1:
                history.pop()
            return "Done."
        if name == "close_window":
            handle = self._front_handle() if value.lower() in ("this", "this window", "it") else next((h for h, t, p in self.listed() if value.lower() in (t + p).lower()), 0)
            if not handle:
                return f"I see no window called {value}."
            self.order.remove(handle)
            title = self.windows.pop(handle)["history"][-1][0]
            return f"Closing {title}."
        return "Done."


def front(d, *words):
    return bool(d.order) and all(w.lower() in f"{d.program_in_front()} {d.now()[0]} {d.now()[2]}".lower() for w in words)


def told(*words):
    return lambda d, a: any(w.lower() in a.line.lower() for w in words)


# (what it is about, what the user says one after the other, whether it is right at the end)
OPENED = ["open spotify", "open youtube.com", "open steam"]
CASES = [
    ("back", [*OPENED, "go back to the previous window"], lambda d, a: front(d, "youtube")),
    ("back", [*OPENED, "go back two steps"], lambda d, a: front(d, "spotify")),
    ("back", ["open lamps.example", "open wikipedia.org", "open spotify", "open steam", "go back to the page you opened before that"], lambda d, a: front(d, "wikipedia")),
    ("back", ["open lamps.example", "open wikipedia.org", "open github.com", "take me back to the lamps"], lambda d, a: front(d, "lamp")),
    ("back", ["open youtube.com", "click how to fix a bicycle", "open discord", "I want to see that bicycle video again"], lambda d, a: front(d, "bicycle")),
    ("back", ["open steam", "open discord", "open notepad", "close it", "open the one you just closed again"], lambda d, a: front(d, "notepad")),
    ("did", [*OPENED, "what did you just do"], told("steam")),
    ("did", [*OPENED, "what did you do two steps ago"], told("youtube")),
    ("worked", ["open lamps.example", "click dead button", "did it work"], told("no", "nothing", "not")),
    ("worked", ["open spotify", "did that work"], told("yes", "spotify")),
    ("here", [*OPENED, "where am i"], told("steam")),
    ("here", ["open youtube.com", "open steam", "open lamps.example", "what can I do here"], told("lamp", "basket")),
    ("here", ["open youtube.com", "open wikipedia.org", "open the second one"], lambda d, a: front(d, "istanbul") or front(d, "black hole")),
    ("this", ["open youtube.com", "click cat plays the piano", "now the lamp one instead"], lambda d, a: front(d, "lamp")),
    ("this", ["open spotify", "open steam", "close the other one"], lambda d, a: "spotify" not in [w["program"] for w in d.windows.values()] and front(d, "steam")),
    ("this", ["open steam", "same for discord"], lambda d, a: front(d, "discord")),
]
# Written after Focus had learned to remember, and never used to improve it
UNSEEN = [
    ("back", ["open steam", "open wikipedia.org", "open discord", "that wasn't it, take me to where I was before"], lambda d, a: front(d, "wikipedia")),
    ("back", ["open github.com", "open spotify", "open steam", "open discord", "go back to what you opened three steps ago"], lambda d, a: front(d, "github")),
    ("back", ["open spotify", "open steam", "close it", "oops, bring that back"], lambda d, a: front(d, "steam")),
    ("back", ["open wikipedia.org", "click black hole", "open steam", "take me back to the black hole article"], lambda d, a: front(d, "black hole")),
    ("did", ["open news.example", "click sport", "open steam", "which page did you open first"], told("news")),
    ("worked", ["open lamps.example", "click dead button", "why is nothing happening"], told("nothing", "dead button", "not", "didn't")),
    ("here", ["open steam", "open youtube.com", "read me what is on this page"], told("cat", "bicycle", "lamp")),
    ("here", ["open spotify", "open github.com", "show me the issues"], lambda d, a: front(d, "issues") or d.did[-1][0] == "point_at" and "issues" in str(d.did[-1]).lower()),
    ("this", ["open wikipedia.org", "click istanbul", "actually I meant coffee"], lambda d, a: front(d, "coffee")),
    ("several", ["open steam", "open spotify and discord and then go back to steam"], lambda d, a: front(d, "steam") and len(d.windows) == 3),
    ("several", ["open steam", "go to github.com, open the issues and tell me what is there"], lambda d, a: any("issues" in str(x).lower() for x in d.did) and front(d, "github.com")),
]
if os.environ.get("UNSEEN"):
    CASES = UNSEEN
asked = []
s = load(root / "settings.json")
llm = OllamaChat(s.ollama_url, s.llm_model, s.num_ctx, s.num_gpu, s.temperature, s.max_tokens)
right, took = {}, []
only = os.environ.get("ONLY", "")
for about, talk, good in CASES:
    if only and only not in about + " ".join(talk):
        continue
    if idle_seconds() < 5:
        print("The user is back, so I stop here.")
        break
    desk = Desktop()
    box = Toolbox(s, S(volume=1), None)
    for name in module._TOOLS:
        box.tools[name].run = lambda _n=name, **k: desk.act(_n, k)
        box.tools[name].confirm = lambda **k: None
    box.screen = desk
    module.windows = finder.windows = real.windows = desk.listed
    module.go_to = desk.front
    module._keyed = lambda: 0.0
    service = S(settings=s, engine=S(tools=box, _words=router, _several=lambda t: None, _local=lambda line: line, replying=False), loading=[], type=lambda t: None, llm=llm)
    agent = module.FocusAgent(service, lambda: None)
    for words in talk:
        begun = time.monotonic()
        agent.hear(words)
        while agent.state in ("working", "loading") and time.monotonic() - begun < 25:
            time.sleep(0.005)
        if agent.state == "asking":
            asked.append(f"{words}: {agent.question}")
            agent.answer(True)
            while agent.state in ("working", "asking") and time.monotonic() - begun < 25:
                time.sleep(0.005)
    took.append(time.monotonic() - begun)
    ok = good(desk, agent)
    right.setdefault(about, []).append(ok)
    print(f"{'ok   ' if ok else 'WRONG'} {took[-1]:4.1f} s  {about:7}{' > '.join(talk)}\n                 {desk.did[-1] if desk.did else ''} | front: {desk.now()[0]} | says: {agent.line[:140]}", flush=True)
    agent.stop()
print("; ".join(f"{k} {sum(v)}/{len(v)}" for k, v in right.items()), f"| all {sum(map(sum, right.values()))}/{sum(map(len, right.values()))} | the last request took {sorted(took)[len(took) // 2]:.1f} s (median)")
print(f"asked {len(asked)} times", *asked, sep="\n  ")
sys.stdout.flush()
os._exit(0)
