"""Finds what the user describes instead of naming it: "the small thing on the right", "the second one from the left",
"the box next to Search". No model is asked, so it takes a few milliseconds.

Each part of a description gives every spot a mark between 0 and 1, and the marks are multiplied. The best spot is certain only if it is good and
no other one comes near. Otherwise Focus shows it and asks.
"""
import difflib
import re
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

_FOLD = str.maketrans("éèêëáàâäóòôöúùûüíìîïñç", "eeeeaaaaoooouuuuiiiinc")
_SIDES = {
    "right": r"right(?:most)?|right-?hand", "left": r"left(?:most)?|left-?hand",
    "top": r"top(?:most)?|upper", "bottom": r"bottom|lower",
    "middle": r"middle|cent(?:er|re)"}
_CORNER = r"corner"
_SMALL, _BIG = r"small(?:er|est)?|little|tiny", r"big(?:ger|gest)?|large(?:r|st)?|huge"
_COLOURS = {  # hue in OpenCV's half degrees, or how light a grey is
    "red": (r"red", (0, 180)), "orange": (r"orange", (13,)), "yellow": (r"yellow", (28,)), "green": (r"green", (60,)),
    "blue": (r"blue", (108,)), "purple": (r"purple|violet", (137,)), "pink": (r"pink", (163,)),
    "white": (r"white", 255), "black": (r"black", 0), "grey": (r"gr[ea]y", 128)}
_KINDS = {
    "button": (r"buttons?", {"button", "splitbutton"}), "field": (r"box|field|input", {"edit", "combobox"}),
    "icon": (r"icons?", {"button", "splitbutton", "hyperlink", "listitem", "shape", "menuitem", "tabitem"}), "link": (r"links?", {"hyperlink"}),
    "tab": (r"tabs?", {"tabitem"}), "row": (r"row|line|message|mail|item", {"listitem", "dataitem", "treeitem", "hyperlink"}),
    "tick": (r"check ?box|tick", {"checkbox", "radiobutton"})}
_ORDER = {r"first": 0, r"second": 1, r"third": 2, r"fourth": 3, r"fifth": 4, r"last": -1}
_NEAR = {
    "right": r"(?:to the |on the )?right of", "left": r"(?:to the |on the )?left of", "below": r"below|under(?:neath)?|beneath", "above": r"above|over", "beside": r"next to|beside|near|by"}
_EMPTY = (r"press|click|tap|hit|push|please|the|an?|that|this|these|those|there|here|over|on|in|at|of|to|from|my|very|really|look|see|hey|one|ones|things?|spots?|places?|part|area|side|hand|it|is|with|coloured|colored|up|down|"
          r"window|screen|i|e|a|and")
# What programs call the same thing
_SAME = [("settings", "options", "preferences"), ("search", "find"), ("delete", "remove"), ("close", "exit"), ("back", "previous"), ("forward", "next"), ("picture", "image", "photo"), ("profile", "account", "my account", "avatar", "user")]


def fold(text: str) -> str:
    """Small letters without marks, which speech recognition and programs write now and then."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", " ", re.sub(r"['’]\w*", "", text.translate(_FOLD).lower()))).strip()


@dataclass
class Wish:
    sides: set[str] = field(default_factory=set)
    corner: bool = False
    size: int = 0  # -1 small, 1 large
    colour: str = ""
    kind: str = ""
    order: int | None = None
    near: tuple[str, str] | None = None  # (where, the name of the other thing)
    name: str = ""  # words that are left, probably from its name

    @property
    def tells(self) -> bool:
        """It says where the thing is or how it looks, and does not only name it."""
        return bool(self.sides or self.size or self.colour or self.near or self.order is not None)


def parse(text: str) -> Wish:
    wish, said = Wish(), fold(text)
    for where, english in _NEAR.items():
        if m := re.fullmatch(rf"(.*?)\b(?:{english}) (?:the |my )?(.+)", said):
            wish.near, said = (where, m[2]), m[1]
            break

    def take(pattern: str) -> bool:
        nonlocal said
        left = re.sub(rf"(?<!\S)(?:{pattern})(?!\S)", " ", said)
        found, said = left != said, left
        return found

    for colour, (words, _) in _COLOURS.items():
        if take(words):
            wish.colour = colour
    for words, number in _ORDER.items():
        if take(words):
            wish.order = number
    wish.sides = {side for side, words in _SIDES.items() if take(words)}
    wish.corner = take(_CORNER)
    wish.size = -1 if take(_SMALL) else 1 if take(_BIG) else 0
    for kind, (words, _) in _KINDS.items():
        if take(words):
            wish.kind = wish.kind or kind
    take(_EMPTY)
    wish.name = re.sub(r"\s+", " ", said).strip()
    return wish


def same(one: str, other: str) -> bool:
    """Two names for the same thing, such as Settings and Options."""
    one, other = fold(one), fold(other)
    return any(one in row and other in row for row in _SAME)


def likeness(wanted: str, name: str) -> float:
    wanted, name = fold(wanted), fold(name)
    if not wanted or not name:
        return 0.0
    if wanted == name or same(wanted, name):
        return 1.0
    if re.search(rf"\b{re.escape(wanted)}", name):
        return 0.9
    if any(re.search(rf"\b{re.escape(word)}" + (r"" if len(word) > 4 else r"\b"), name) for row in _SAME if wanted in row for word in row):
        return 0.85  # a profile picture is often called "Google Account: Anna"
    return difflib.SequenceMatcher(None, wanted, name).ratio()


def _named(wanted: str, name: str) -> float:
    """The mark for its name. A picture without a name may be what is meant. One with quite another name is not."""
    if not name:
        return 0.35
    like = likeness(wanted, name)
    return like if like >= 0.6 else max(0.05, 0.4 * like)


def _colour(colour: str, piece: np.ndarray) -> float:
    """How much of a piece of the picture (RGB) has this colour."""
    import cv2

    if piece.size == 0:
        return 0.0
    hue, full, light = (c.astype(int) for c in cv2.split(cv2.cvtColor(piece, cv2.COLOR_RGB2HSV)))
    wanted = _COLOURS[colour][1]
    if isinstance(wanted, int):
        return float(((full < 50) & (abs(light - wanted) < 60)).mean())
    return min(1.0, 2.5 * float(((full > 80) & (light > 70) & np.any([np.abs(hue - h) < 11 for h in wanted], axis=0)).mean()))


def rank(wish: Wish, spots: list, area: tuple[int, int, int, int], picture: Callable[[], tuple[np.ndarray, int, int]] | None = None) -> list[tuple[float, object]]:
    """[(mark, spot)], the best first. area is the window, picture() gives its pixels and where they begin."""
    left, top, right, bottom = area
    wide, high = max(1, right - left), max(1, bottom - top)
    spots = [s for s in spots if s.w * s.h < 0.4 * wide * high]  # not the whole page
    if wish.near:
        return _beside(wish, spots, area, picture)
    if not spots:
        return []
    sizes = np.array([max(1, s.w * s.h) for s in spots], float)
    shot = picture() if wish.colour and picture else None
    marks = []
    for spot, size in zip(spots, sizes):
        x, y, mark = (spot.x - left) / wide, (spot.y - top) / high, 1.0
        for side in wish.sides:
            far = {"right": x, "left": 1 - x, "bottom": y, "top": 1 - y}.get(side)
            if far is None:  # the middle, of the width, the height or both
                off = [abs(x - 0.5)] * (not wish.sides & {"left", "right"}) + [abs(y - 0.5)] * (not wish.sides & {"top", "bottom"})
                mark *= max(0.02, 1 - 1.8 * max(off, default=0))
            else:
                mark *= (max(0.02, 1 - 3 * (1 - far)) if wish.corner else 1.0 if far > 0.93 else max(0.02, min(1.0, 1.6 * far - 0.55)))
        if wish.size:
            part = float((sizes < size).mean()) if wish.size > 0 else float((sizes > size).mean())
            mark *= 0.25 + 0.75 * part
        if wish.kind:
            mark *= 1.0 if spot.kind in _KINDS[wish.kind][1] else 0.25
        if wish.name:
            mark *= _named(wish.name, spot.name)
        if shot and mark > 0.02:
            pixels, x0, y0 = shot
            mark *= 0.05 + 0.95 * _colour(wish.colour, pixels[max(0, spot.y - spot.h // 2 - y0): spot.y + spot.h // 2 - y0 + 1, max(0, spot.x - spot.w // 2 - x0): spot.x + spot.w // 2 - x0 + 1])
        if spot.kind == "text":
            mark *= 0.6
        if not wish.corner and not wish.name and spot.y - top < 45 and spot.x > right - 170 and not spot.inside:
            mark *= 0.3  # minimize, maximize and close are hardly ever meant
        marks.append((mark, spot))
    marks.sort(key=lambda m: -m[0])
    return marks if wish.order is None else _count(wish, marks)


def _count(wish: Wish, marks: list) -> list:
    """The second of those that fit. A row is counted from the left, and a column from the top."""
    fit = [s for m, s in marks if m >= 0.5 * marks[0][0]]
    kinds = [s.kind for s in fit]
    if not wish.kind and not wish.name:  # "the second one" of a list is a line of that list
        lines = [s for s in fit if s.kind in ("listitem", "dataitem", "treeitem")]
        kind = "listitem" if len(lines) > 1 else max(set(kinds), key=kinds.count)
        fit = lines if len(lines) > 1 else [s for s in fit if s.kind == kind]
    across = np.ptp([s.x for s in fit]) > np.ptp([s.y for s in fit])
    fit.sort(key=lambda s: (s.x, s.y) if across else (s.y, s.x))
    at = wish.order
    if across and "right" in wish.sides and at >= 0 or not across and "bottom" in wish.sides and at >= 0:
        at = -1 - at  # the second from the right
    if not -len(fit) <= at < len(fit):
        return [(0.3, s) for s in fit]
    chosen = fit[at]
    if wish.kind and chosen.kind not in _KINDS[wish.kind][1]:
        return [(0.3, chosen), *((0.2, s) for s in fit if s is not chosen)]  # the window has none of that kind
    return [(0.95, chosen), *((0.4, s) for s in fit if s is not chosen)]


def _beside(wish: Wish, spots: list, area, picture) -> list:
    where, name = wish.near
    named = sorted(((likeness(name, s.name) + (0.02 if s.kind != "text" else 0), s) for s in spots), key=lambda m: -m[0])
    if not named or named[0][0] < 0.7:
        return []
    rest = Wish(size=wish.size, colour=wish.colour, kind=wish.kind, name=wish.name)
    others = [s for s in spots if s is not named[0][1]]
    looks = {id(s): m for m, s in rank(rest, others, area, picture)} if rest.tells or rest.kind or rest.name else {}
    found = [(m * looks.get(id(s), 1.0 if not looks else 0.0), s) for m, s in _toward(where, named[0][1], others)]
    return sorted(found, key=lambda m: -m[0])


def _toward(where: str, start, spots: list) -> list[tuple[float, object]]:
    """The nearest things in one direction."""
    found = []
    for s in spots:
        dx, dy = s.x - start.x, s.y - start.y
        gap_x, gap_y = max(0, abs(dx) - (s.w + start.w) // 2), max(0, abs(dy) - (s.h + start.h) // 2)
        if abs(dx) + abs(dy) < 4:
            continue
        forward, aside = {"right": (dx, gap_y), "left": (-dx, gap_y), "below": (dy, gap_x), "above": (-dy, gap_x), "beside": (abs(dx) + 1, gap_y)}[where]
        if forward > 0:
            found.append((gap_x + gap_y + 3 * aside, s))
    found.sort(key=lambda f: f[0])
    return [(1 / (1 + 0.6 * i), s) for i, (_, s) in enumerate(found[:8])]


def certain(marks: list) -> bool:
    return bool(marks) and marks[0][0] >= 0.55 and (len(marks) == 1 or marks[1][0] <= 0.72 * marks[0][0])


_MOVE = {"right": r"(?:the )?(?:one )?(?:(?:more |further )?(?:to the |on the )?right)", "left": r"(?:the )?(?:one )?(?:(?:more |further )?(?:to the |on the )?left)",
         "below": r"(?:the )?(?:one )?(?:lower|below|down|under(?: it)?|further down)", "above": r"(?:the )?(?:one )?(?:higher|above|up|over(?: it)?|further up)"}


def moved(text: str, start, spots: list):
    """The user sees which spot was meant and corrects it: "the one below", "further right". The spot there, or None."""
    said = re.sub(r"^(?:(?:no|not that(?: one)?)[\s,]+)+|\s+(?:one)$", "", fold(text))
    for where, words in _MOVE.items():
        if re.fullmatch(words, said):
            found = _toward(where, start, spots)
            return found[0][1] if found else None
    return None


def shapes(pixels: np.ndarray, left: int, top: int) -> list[tuple[str, str, int, int, bool, int, int]]:
    """Things that stand out in the picture, for windows that do not describe themselves, such as games."""
    import cv2

    edges = cv2.Canny(cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY), 60, 160)
    joined = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    count, _, boxes, _ = cv2.connectedComponentsWithStats(joined)
    found = []
    for x, y, w, h, _ in sorted(boxes[1:count].tolist(), key=lambda b: -b[2] * b[3])[:150]:
        if w >= 12 and h >= 10 and w * h < 0.25 * pixels.shape[0] * pixels.shape[1]:
            found.append(("", "shape", left + x + w // 2, top + y + h // 2, True, w, h))
    return found
