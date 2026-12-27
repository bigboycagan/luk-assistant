"""The orb: a small blue cloud that LUK lives in. It breathes: slowly at rest, deeper while LUK listens, quickly while LUK thinks,
and with the voice while LUK speaks."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from app.interface.look import MIC_OFF, Spring, mix

# Top, middle and bottom of the cloud
AWAKE = tuple(map(QColor, ("#D2EDFF", "#62B1F8", "#2467E3")))
MARK = tuple(map(QColor, ("#FFF0C8", "#E7B64A", "#A9741A")))  # Mark's gold, a sibling of LUK's blue
MIST = tuple(map(QColor, ("#FFFFFF", "#D3E6FA", "#86B2E6")))  # Focus: a real cloud, light enough to be gone at once
OFF = tuple(map(QColor, ("#A3AEBC", "#6B7788", "#475163")))
_FAULT = tuple(map(QColor, ("#FFE0CF", "#F09C7C", "#C95A46")))
_POINTS = 96

# Breaths per second and how deep they go, for each state
_BREATH = {"asleep": (0.2, 0.55), "listening": (0.42, 1.0), "hearing": (0.42, 0.7), "thinking": (0.95, 0.8), "speaking": (0.5, 0.6), "loading": (0.6, 0.5), "off": (0.0, 0.0), "error": (0.2, 0.3)}


def cloud(centre: QPointF, radius: float, petals: int, depth: float, turn: float) -> QPainterPath:
    """A circle with soft petals. Depth 0 is a plain circle."""
    path = QPainterPath()
    for i in range(_POINTS):
        angle = 2 * math.pi * i / _POINTS
        bump = math.sqrt(math.cos(petals * (angle - turn) / 2) ** 2 + 0.06)  # the root keeps the folds round
        r = radius * (1 + depth * (bump - 0.64))
        point = QPointF(centre.x() + r * math.cos(angle), centre.y() + r * math.sin(angle))
        path.lineTo(point) if i else path.moveTo(point)
    path.closeSubpath()
    return path


def paint(painter: QPainter, centre: QPointF, radius: float, colours=AWAKE, depth: float = 0.2, turn: float = 0.35, light: float = 0.0, glyph: str = "") -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    _shine(painter, centre, radius, colours, light)
    shapes = _shapes(centre, radius, depth, turn)
    _body(painter, centre, radius, colours, shapes)
    if glyph:  # Mark carries a code mark in its middle, and a darker rim so the gold still reads on a white page
        _rim(painter, radius, colours, shapes[0])
        _engrave(painter, centre, radius, glyph)


def _shine(painter: QPainter, centre: QPointF, radius: float, colours, light: float) -> None:
    """Light that falls on the glass around it."""
    if light > 0.02:
        painter.setPen(Qt.PenStyle.NoPen)
        reach = min(radius * 1.55, centre.x(), centre.y())  # all of it fits into the widget, so no edge is cut off
        glow, colour = QRadialGradient(centre, reach), QColor(colours[1])
        for at, alpha in ((0.55, 0.42), (1.0, 0.0)):
            colour.setAlphaF(alpha * light)
            glow.setColorAt(at, colour)
        painter.setBrush(glow)
        painter.drawEllipse(centre, reach, reach)


def _shapes(centre: QPointF, radius: float, depth: float, turn: float) -> tuple[QPainterPath, QPainterPath]:
    """The cloud, and a second, smaller one that turns the other way inside, so that the light seems to move through it."""
    return cloud(centre, radius, 7, depth, turn), cloud(centre + QPointF(0, -radius * 0.06), radius * 0.62, 5, depth * 1.5, -turn * 1.4)


def _body(painter: QPainter, centre: QPointF, radius: float, colours, shapes) -> None:
    body = QLinearGradient(centre.x() - radius * 0.3, centre.y() - radius, centre.x() + radius * 0.3, centre.y() + radius)
    for at, colour in zip((0.0, 0.5, 1.0), colours):
        body.setColorAt(at, colour)
    painter.setBrush(body)
    painter.setPen(QPen(QColor(255, 255, 255, 150), radius * 0.07))
    painter.drawPath(shapes[0])
    inner = QLinearGradient(centre.x(), centre.y() - radius * 0.7, centre.x(), centre.y() + radius * 0.6)
    inner.setColorAt(0.0, QColor(255, 255, 255, 150))
    inner.setColorAt(1.0, QColor(255, 255, 255, 8))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(inner)
    painter.drawPath(shapes[1])


def _rim(painter: QPainter, radius: float, colours, outline: QPainterPath) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(colours[2].darker(135), max(1.0, radius * 0.05)))
    painter.drawPath(outline)


def _engrave(painter: QPainter, centre: QPointF, radius: float, glyph: str, clear: float = 1.0) -> None:
    letters = QFont("Consolas")
    letters.setBold(True)
    letters.setPixelSize(max(7, round(radius * 0.92)))
    painter.setFont(letters)
    box = QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius)
    painter.setPen(QColor(255, 255, 255, round(210 * clear)))
    painter.drawText(box.translated(0, radius * 0.04), Qt.AlignmentFlag.AlignCenter, glyph)
    painter.setPen(QColor(90, 58, 5, round(230 * clear)))
    painter.drawText(box, Qt.AlignmentFlag.AlignCenter, glyph)


def _front(centre: QPointF, radius: float, share: float, turn: float) -> QPainterPath:
    """What has become gold: it grows out of one petal and flows ahead in some places, like metal that is still soft."""
    angle = turn + math.pi * 0.72  # it stays on the same petal while the cloud turns
    start = centre + QPointF(math.cos(angle), math.sin(angle)) * radius
    reach, path = radius * 2.3 * share, QPainterPath()
    for i in range(_POINTS):
        a = 2 * math.pi * i / _POINTS
        flow = 0.13 * math.sin(3 * a + 5 * share) + 0.09 * math.sin(7 * a - 9 * share + 1.3) + 0.04 * math.sin(13 * a + 14 * share)
        r = reach * (1 + flow)
        point = start + QPointF(math.cos(a + angle), math.sin(a + angle)) * r
        path.lineTo(point) if i else path.moveTo(point)
    path.closeSubpath()
    return path


def gild(painter: QPainter, centre: QPointF, radius: float, colours, share: float, depth: float, turn: float, light: float, glyph: str) -> None:
    """Midas: gold creeps over the blue cloud from one petal. Share 0 is LUK's blue, 1 is Mark's gold with its code mark."""
    if share > 0.995:
        paint(painter, centre, radius, MARK, depth, turn, light, glyph)
        return
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    _shine(painter, centre, radius, colours, light * (1 - share))
    _shine(painter, centre, radius, MARK, light * share)
    shapes = _shapes(centre, radius, depth, turn)
    _body(painter, centre, radius, colours, shapes)
    if share < 0.004:
        return
    gold = _front(centre, radius, share, turn)
    painter.save()
    painter.setClipPath(shapes[0])
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(10, 40, 110, 90), radius * 0.2))  # the metal lies on the glass and shades it
    painter.drawPath(gold)
    painter.restore()
    painter.save()
    painter.setClipPath(gold)
    _body(painter, centre, radius, MARK, shapes)
    _rim(painter, radius, MARK, shapes[0])
    painter.setClipPath(shapes[0], Qt.ClipOperation.IntersectClip)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for width, colour in ((0.42, QColor(255, 170, 40, 120)), (0.2, QColor(255, 226, 130, 210)), (0.09, QColor(255, 252, 232))):  # still molten at its edge
        painter.setPen(QPen(colour, radius * width))
        painter.drawPath(gold)
    painter.restore()
    if share > 0.9:  # the mark rises out of the metal at the very end
        _engrave(painter, centre, radius, glyph, (share - 0.9) * 10)


_PUFFS = ((-0.54, 0.20, 0.40), (-0.22, -0.20, 0.47), (0.27, -0.10, 0.42), (0.60, 0.24, 0.35), (0.02, 0.24, 0.42))  # x, y and size


def _sky(angle: float, drift: float) -> float:
    """How far the outline of the cloud of Focus is from its middle in this direction. The puffs swell a little in turns."""
    x, y, far = math.cos(angle), math.sin(angle), 0.0
    for i, (px, py, size) in enumerate(_PUFFS):
        size *= 1 + 0.035 * math.sin(drift + 1.7 * i)
        along = px * x + py * y
        if (inside := size * size - (px * px + py * py - along * along)) > 0:
            far = max(far, along + math.sqrt(inside))
    if y > 0.05:  # it lies flat below, with round corners
        far = (far**-9 + (0.55 / y) ** -9) ** (-1 / 9)
    return far * 1.2


def _drawn(centre: QPointF, radius: float, share: float, petals: int, depth: float, turn: float, drift: float) -> QPainterPath:
    """An outline between LUK's petals, share 0, and the cloud of Focus, share 1. The petals grow soft before the cloud comes out."""
    path, soft = QPainterPath(), max(0.0, 1 - 1.5 * share)
    grown = share * share * (3 - 2 * share)
    for i in range(2 * _POINTS):
        angle = math.pi * i / _POINTS
        bump = math.sqrt(math.cos(petals * (angle - turn) / 2) ** 2 + 0.06)
        r = radius * ((1 + depth * soft * (bump - 0.64)) * (1 - grown) + _sky(angle, drift) * grown)
        point = QPointF(centre.x() + r * math.cos(angle), centre.y() + r * math.sin(angle) + radius * 0.06 * grown)
        path.lineTo(point) if i else path.moveTo(point)
    path.closeSubpath()
    return path


def _level(centre: QPointF, radius: float, left: float, turn: float) -> QPainterPath:
    """The gold that is still in the cloud, as something liquid. left 1 is full."""
    top = centre.y() + radius * (1.25 - 2.5 * left)
    path, wave = QPainterPath(QPointF(centre.x() - 1.4 * radius, centre.y() + 1.6 * radius)), radius * 0.07 * min(1.0, 6 * left * (1 - left))
    for i in range(41):
        x = -1.4 + 2.8 * i / 40
        path.lineTo(centre.x() + x * radius, top + wave * (math.sin(4.2 * x + 2.3 * turn) + 0.5 * math.sin(7.9 * x - 3.1 * turn)))
    path.lineTo(centre.x() + 1.4 * radius, centre.y() + 1.6 * radius)
    path.closeSubpath()
    return path


def drift(painter: QPainter, centre: QPointF, radius: float, share: float, gold: bool = False, way: float = 1.0, colours=AWAKE, depth: float = 0.16, turn: float = 0.35,
          light: float = 0.0, glyph: str = "</>") -> None:
    """Between Focus and another agent. Share 1 is the cloud, and 0 is LUK, or Mark if gold.

    LUK's petals soften into the cloud, and gather out of it again. Mark's gold evaporates into it, and on the way back it rains
    inside the cloud until it is full of gold. way says where it is going, 1 to the cloud and -1 away from it, and may be in between
    while it turns round."""
    share = min(1.0, max(0.0, share))
    if share < 0.004:
        paint(painter, centre, radius, MARK if gold else colours, depth, turn, light, glyph if gold else "")
        return
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = min(1.0, share * 1.35) if gold else share  # out of the gold the form is ready first, and the last of the metal goes then
    now = MIST if gold else [mix(a, b, share) for a, b in zip(colours, MIST)]
    _shine(painter, centre, radius, now, light * (share if gold else 1.0))
    outer = _drawn(centre, radius, shape, 7, depth, turn, turn)
    shapes = outer, _drawn(centre + QPointF(-0.06 * radius * shape, -radius * 0.06), radius * 0.62, shape, 5, depth * 1.5, -turn * 1.4, -turn)
    _body(painter, centre, radius, now, shapes)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(70, 115, 175, round(120 * share)), max(0.8, radius * 0.03)))  # white glass on a white page needs an edge
    painter.drawPath(outer)
    if not gold or share > 0.996:
        return
    left = 1 - share
    metal = _level(centre, radius, left, turn)
    _shine(painter, centre, radius, MARK, light * left)
    painter.save()
    painter.setClipPath(outer)
    if way < 0:  # drops, each on its own way down to the surface
        surface = centre.y() + radius * (1.25 - 2.5 * left)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(7):
            fall = (turn * 0.55 + i * 0.618) % 1
            x, top = centre.x() + radius * (-0.66 + 1.32 * ((i * 0.382) % 1)), centre.y() - radius * 0.75
            y, size = top + (surface + 0.1 * radius - top) * fall * fall, radius * (0.032 + 0.014 * (i % 3))
            if surface > top + radius * 0.15:
                shown = QColor(MARK[1])
                shown.setAlphaF(min(1.0, -way * 4 * fall, 1.0) * min(1.0, 3 * left + 0.4))
                painter.setBrush(shown)
                painter.drawEllipse(QPointF(x, y), size, size * (1.3 + 1.5 * fall))
    painter.setClipPath(metal, Qt.ClipOperation.IntersectClip)
    _body(painter, centre, radius, MARK, shapes)
    _rim(painter, radius, MARK, outer)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for width, colour in ((0.16, QColor(255, 214, 120, 150)), (0.06, QColor(255, 250, 226, 235))):  # light lies on its surface
        painter.setPen(QPen(colour, radius * width))
        painter.drawPath(metal)
    if left > 0.75:
        _engrave(painter, centre, radius, glyph, (left - 0.75) * 4)
    painter.restore()
    if way > 0:  # vapour, warm where it leaves the metal and white where it becomes cloud
        surface = centre.y() + radius * (1.25 - 2.5 * left)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(6):
            rise = (turn * 0.32 + i * 0.618) % 1
            at = QPointF(centre.x() + radius * (-0.6 + 1.2 * ((i * 0.382) % 1) + 0.09 * math.sin(6 * rise + i)), surface - radius * 0.85 * rise)
            size, warm = radius * (0.10 + 0.20 * rise), mix(MARK[0], MIST[0], rise)
            strength = way * 0.62 * math.sin(math.pi * rise) * min(1.0, 5 * left, 6 * share)
            puff = QRadialGradient(at, size)
            for stop, part in ((0.0, 1.0), (1.0, 0.0)):
                warm.setAlphaF(strength * part)
                puff.setColorAt(stop, warm)
            painter.setBrush(puff)
            painter.drawEllipse(at, size, size)


class Orb(QWidget):
    def __init__(self, size: int):
        super().__init__()
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pressed = False
        self._font = QFont()
        self._font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        self._font.setPixelSize(round(size * 0.36))
        self.state, self.loaded = "loading", 0.0  # loaded is the share of LUK that is ready
        self.mode = "luk"  # "mark" makes it gold, carries a code mark, and breathes livelier
        self.morph = 1.0  # in mark mode: the share that is gold. 0 is still LUK's blue. Driven over the real model-load time
        self.cloud, self.gold = Spring(0.0, 0.62), False  # how far it is the cloud of Focus, and whether the other end is Mark's gold and not LUK's blue
        self._way = self._last = 0.0
        self._level = self._turn = self._light = self._phase = self._spin = 0.0
        self._pace, self._deep = _BREATH["asleep"]
        self._depth, self._colours = 0.1, list(OFF)

    @property
    def busy(self) -> bool:
        return self.state not in ("asleep", "off", "error")

    @property
    def breath(self) -> float:
        """0 is breathed out, 1 is breathed in. In goes quicker than out, and at the end there is a rest."""
        return (math.exp(math.sin(2 * math.pi * self._phase - math.pi / 2)) - 1 / math.e) / (math.e - 1 / math.e)

    def advance(self, dt: float, mic: float, speaker: float, still: bool) -> None:
        source = {"speaking": speaker, "listening": mic, "hearing": mic}.get(self.state, 0.0)
        goal = min(1.0, math.sqrt(source) * 1.9)
        share = lambda per_second: 1 - math.exp(-per_second * dt)  # noqa: E731 - the same pace at every frame rate
        self._level += (goal - self._level) * share(26 if goal > self._level else 8)
        pace, deep = _BREATH.get(self.state, _BREATH["asleep"])
        if self.mode == "mark":  # Mark is livelier than LUK's calm breath, so the eye tells the two apart by movement
            pace, deep = pace * (1 + 0.7 * self.morph), deep * (1 + 0.15 * self.morph)
        self._pace += (pace - self._pace) * share(3)  # the rhythm changes gradually, and never jumps
        self._deep += (deep - self._deep) * share(3)
        breath = self.breath
        light = {"asleep": 0.1 + 0.4 * breath, "off": 0.0}.get(self.state, 0.4 + 0.35 * breath) + 0.45 * self._level
        self._light += (light - self._light) * share(6)
        depth = {"asleep": 0.12, "off": 0.05, "thinking": 0.24}.get(self.state, 0.16) + 0.16 * self._level
        self._depth += (depth - self._depth) * share(9)
        goals = {"error": _FAULT, "off": OFF}.get(self.state, AWAKE)
        if self.state == "loading":  # the colour comes as the model gets ready
            goals = [mix(a, b, 0.25 + 0.75 * self.loaded) for a, b in zip(OFF, AWAKE)]
        if self.mode == "mark" and not self.gold:
            way = self.cloud.value = self.cloud.target = 0.0
        elif self.mode == "mark":  # the user comes from Focus: Mark's gold fills the cloud as far as it is there
            self.cloud.value = self.cloud.target = 1 - self.morph
            way, self._last = -1.0 if self._last <= self.morph else 1.0, self.morph
        else:
            goal = self.cloud.target
            way = 0.0 if abs(goal - self.cloud.value) < 0.01 else math.copysign(1.0, goal - self.cloud.value)
            if still:
                self.cloud.value, self.cloud.speed = goal, 0.0
            else:
                self.cloud.step(dt)
        self._way += (way - self._way) * share(9)  # it may turn round halfway, and what rises then begins to fall
        self._colours = [mix(a, b, share(7)) for a, b in zip(self._colours, goals)]
        if not still:
            spin = {"asleep": 0.22, "off": 0.0, "thinking": 2.6, "loading": 1.2}.get(self.state, 0.5 + 1.2 * self._level)
            if self.mode == "mark":
                spin *= 1 + 0.6 * self.morph
            self._spin += (spin - self._spin) * share(4)
            self._turn += dt * self._spin
            self._phase += dt * self._pace
        self.update()

    def paintEvent(self, _event) -> None:
        centre = QPointF(self.width() / 2, self.height() / 2)
        radius = self.width() * (0.325 + 0.055 * self._deep * self.breath + 0.055 * self._level)
        painter = QPainter(self)
        radius *= 0.93 if self.pressed else 1.0
        if self.cloud.value > 0.004 and self.state not in ("off", "error"):
            drift(painter, centre, radius, self.cloud.value, self.gold, self._way, self._colours, self._depth, self._turn, self._light)
        elif self.mode == "mark" and self.state not in ("off", "error"):
            gild(painter, centre, radius, self._colours, self.morph, self._depth, self._turn, self._light, "</>")
        else:
            paint(painter, centre, radius, self._colours, self._depth, self._turn, self._light)
        if self.state == "off":  # colour alone would not say it to everyone
            painter.setFont(self._font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, MIC_OFF)
