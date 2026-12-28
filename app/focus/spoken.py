"""What people say to Focus and never type: "down", "back", "to Chrome", the name of a button. Each has one meaning, so no model is asked."""
import re
from collections.abc import Callable

from app.focus import place
from app.tools.screen import KEYS, best, plain

Step = tuple[str, dict]
_NAME = re.compile(r"\b(?:hey|hay|hi|ey|he|ok|okay)[\s,]+(?:fo[ck]us+(?:ed)?|phocus|pho[ck]us|fogus|vo[ck]us)\b[\s,.!?]*", re.I)
_FILL = re.compile(r"^(?:(?:please|now|and|then|okay|ok|so|well|um+|uh+)[,\s]+|(?:can|could|would|will) you (?:please )?)+|[,\s]+(?:please|now|for me)$", re.I)
_END = r"(?:that(?:'s| is| will be) (?:all|it)|i(?:'m| am) done|stop listening|(?:good)?bye|(?:close|quit|exit|leave|stop|turn off) focus(?: mode)?|focus off|go away)"
_STOP = r"(?:(?:no )?(?:stop|wait|cancel|hold on|don't|leave it|never ?mind)(?: (?:it|that|this))?)"
_AGAIN = r"(?:(?:do (?:it|that) |once |one )?(?:again|more)|(?:one |once )more(?: time)?|repeat(?: that| it)?)"
_BIT = r"(?: (?:a (?:bit|little)(?: more)?|more|again|further))?"
_IT = r"(?: (?:it|this|that|(?:the|this) (?:window|app|page)))?"
_FIXED: list[tuple[str, Step]] = [
    (rf"(?:(?:scroll|go|move|page) )?down{_BIT}", ("scroll", {"direction": "down"})),
    (rf"(?:(?:scroll|go|move|page) )?up{_BIT}", ("scroll", {"direction": "up"})),
    (r"(?:(?:scroll|go) )?(?:all the way (?:up|to the top)|(?:back )?to the (?:top|beginning|start))", ("press_key", {"key": "top"})),
    (r"(?:(?:scroll|go) )?(?:all the way (?:down|to the bottom)|to the (?:bottom|end))", ("press_key", {"key": "bottom"})),
    (r"(?:go )?back(?: (?:one|a) page)?|(?:previous|last) page", ("press_key", {"key": "back"})),
    (r"(?:go )?forward", ("press_key", {"key": "forward"})),
    (r"close(?: (?:it|this|this window|the window))?", ("close_window", {"name": "this"})),
    (r"(?:refresh|reload)(?: (?:it|this|the page|this page|the site))?", ("press_key", {"key": "f5"})),
    (r"(?:open )?(?:a )?new tab", ("press_key", {"key": "new tab"})),
    (r"close (?:it|this|the|this one|the current) ?tab", ("press_key", {"key": "close tab"})),
    (r"(?:(?:go|switch) to (?:the )?)?next tab", ("press_key", {"key": "next tab"})),
    (r"(?:(?:go|switch) to (?:the )?)?previous tab", ("press_key", {"key": "previous tab"})),
    (r"undo(?: (?:it|that|this))?", ("press_key", {"key": "undo"})),
    (r"redo(?: (?:it|that|this))?", ("press_key", {"key": "redo"})),
    (r"select (?:all|everything)", ("press_key", {"key": "select all"})),
    (r"(?:copy|cut|paste|save)(?: (?:it|that|this))?", ("press_key", {"key": ""})),
    (r"(?:go |make it )?full ?screen|(?:exit|leave) full ?screen", ("press_key", {"key": "f11"})),
    (rf"minimi[sz]e{_IT}|hide (?:it|this|the window|this window)", ("arrange", {"how": "minimize"})),
    (rf"(?:maximi[sz]e|enlarge){_IT}|make (?:it|this|the window) big(?:ger)?", ("arrange", {"how": "maximize"})),
    (r"(?:restore|make) (?:it|this|the window)(?: small(?:er)?)?", ("arrange", {"how": "restore"})),
    (r"(?:show|go to)(?: me)? (?:the |my )?desktop|minimi[sz]e (?:all|everything)(?: windows)?|hide everything", ("arrange", {"how": "desktop"})),
    (r"(?:(?:tell|show) me )?(?:which|what) (?:window|app|program) (?:is|am i in|do you see)(?: (?:active|in front|open|selected|focused|the active one|this))?(?: (?:now|right now))?|what(?:'s| is) (?:the )?(?:active|current|front) (?:window|app)|(?:which (?:window|app|page|site) am i (?:in|on)|where am i)(?: (?:now|right now))?", ("front", {})),
    (r"(?:show|ask)(?: me)? (?:first|before (?:you )?(?:act|click|do(?:ing)? (?:it|anything)|each step|every step|clicking))", ("show_first", {"on": True})),
    (r"(?:stop asking|(?:just )?do it without asking|don't ask(?: me)?(?: (?:first|again|any ?more))?|act (?:right away|at once))", ("show_first", {"on": False})),
    (r"(?:clear|clean|wipe|erase)(?: (?:the |my )?(?:screen|drawings?|marks?|circles?|arrows?|text|it|that))?|(?:remove|take away) (?:the |that )?(?:drawings?|marks?|circles?|arrows?)", ("clear_screen", {})),
    (rf"(?:move|snap|put|send){_IT} (?:to the |on the )?left(?: side)?", ("arrange", {"how": "left"})),
    (rf"(?:move|snap|put|send){_IT} (?:to the |on the )?right(?: side)?", ("arrange", {"how": "right"})),
]
_SWITCH = re.compile(r"(?:(?:switch|go|change|jump|move|come|get|take me)(?: back| over)? to|bring up|focus on|show(?: me)?|bring(?: back)?) (?:the |my )?(.+?)(?: (?:window|app|program))?", re.I)
_WRITE = re.compile(r"(?:write|type|dictate)(?: (?:this|down))?[:,]? (?!(?:an?|me|to|the|my|back|some|code|down|for|it|another|his|her)\b)(.+)", re.I | re.S)

_COLOUR = {"white": "white", "red": "red", "orange": "orange", "yellow": "yellow", "green": "green", "blue": "blue", "purple": "purple", "pink": "pink"}
_IN_COLOUR = rf"(?:(?: in| with)?(?: big| large)? ({'|'.join(_COLOUR.values())})(?: letters)?)?"
_ON_SCREEN = re.compile(rf"(?:write|put|show|type) (?!me\b)(.+?){_IN_COLOUR} (?:on|onto|to) (?:the |my )?(?:whole )?(?:screen|display){_IN_COLOUR}|(?:write|put|show) (?:on|onto) (?:the |my )?screen[:,]? (.+)", re.I | re.S)
_WHERE = re.compile(r"(?:where(?:'s| is| are)|show me(?: where)?|point (?:at|to|out)|circle|mark|highlight) (?:the |my )?(.+?)(?: is| are)?", re.I)
_PRESS = re.compile(r"(?:(?:can you |could you )?(?:click|press|tap|hit)(?: on)? (.+))", re.I | re.S)
_EXACT = [(re.compile(words), step) for words, step in _FIXED]


_ASKS = re.compile(r"\b(?:what|who|how|why|when)\b|\?")
_LOOK = re.compile(r"(?:look|see|there|over there|that|the|this)\b")


def _colour(said: str | None) -> str:
    return next((name for name, words in _COLOUR.items() if said and re.fullmatch(words, said, re.I)), "white")


def after_name(text: str) -> str | None:
    """What follows "Hey Focus", '' if nothing does, None if it was not called."""
    match = _NAME.search(text)
    return text[match.end():].strip() if match else None


def clean(text: str) -> str:
    said = re.sub(r"\s+", " ", text).strip().strip(".!?…,")
    for _ in range(2):
        said = _FILL.sub("", said).strip()
    return said


def _low(text: str) -> str:
    return text.lower()


def plainly(text: str) -> str:
    return _low(clean(text))


def meant(text: str) -> str:
    """"end" if Focus may stop listening, "stop" to stop what it does, "again" for the last thing once more, or ''."""
    said = _low(clean(text))
    return next((name for name, words in (("end", _END), ("stop", _STOP), ("again", _AGAIN)) if re.fullmatch(words, said)), "")


def route(text: str, window: Callable[[str], int], spots: Callable[[], list] = list) -> Step | None:
    """One step that is meant for sure, or None. window(name) finds an open window, spots() lists what can be clicked right now."""
    said = clean(text)
    low = _low(said)
    for words, (tool, arguments) in _EXACT:
        if words.fullmatch(low):
            return tool, {"key": low.split()[0]} if arguments == {"key": ""} else dict(arguments)
    if m := _SWITCH.fullmatch(said):
        if handle := window(m[1]):
            return "window", {"handle": handle}
    if (m := _ON_SCREEN.fullmatch(said)) and (words := m[1] or m[4]):
        return "show_text", {"text": words, "colour": _colour(m[2] or m[3])}
    if m := _WRITE.fullmatch(said):
        return "type_text", {"text": m[1]}
    if (m := _WHERE.fullmatch(said)) and (place.parse(m[1]).tells or best(m[1], spots())):
        return "point_at", {"how": "circle", "target": m[1]}  # what is not on the screen may be a question about the world
    if (m := _PRESS.fullmatch(said)) and len(said.split()) < 13 and not _ASKS.search(low) and not re.search(r"\b(?:and|then)\b", low) and place.parse(m[1]).tells:
        return "click", {"target": m[1]}  # "press the profile icon at the top right"
    if low in KEYS and len(low) > 3:
        return "press_key", {"key": low}
    name = plain(said)
    if len(name) > 1 and any(s.kind != "text" and plain(s.name) == name for s in spots()):
        return "click", {"target": said}  # the name of a button alone
    if _LOOK.match(low) and (wish := place.parse(said)).tells and not wish.name and len(name.split()) < 13 and not _ASKS.search(low):
        return "click", {"target": said}  # "look, the small thing over there on the right"
    return None
