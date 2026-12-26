"""The lens: a ring with LUK's voice in it. The one thing in the panel that moves."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from app.interface.look import FAINT, FAULT, ICE, MUTED, mix

_LIT = {"hearing", "speaking", "thinking", "loading"}


class Lens(QWidget):
    RADIUS = 54

    def __init__(self):
        super().__init__()
        self.setFixedHeight(156)
        self.state, self.loaded = "loading", 0.0  # loaded is the share of LUK that is ready
        self._level = self._time = self._light = self._arc = self._shown = 0.0
        self._colour = QColor(MUTED)

    def advance(self, dt: float, mic: float, speaker: float, still: bool) -> None:
        source = {"speaking": speaker, "listening": mic, "hearing": mic}.get(self.state, 0.0)
        goal = min(1.0, math.sqrt(source) * 1.9)
        self._level += (goal - self._level) * (0.35 if goal > self._level else 0.12)
        self._light += ((0.55 + 0.45 * self._level if self.state in _LIT else 0.2 if self.state == "listening" else 0.0) - self._light) * 0.1
        self._arc += ((self.state in ("thinking", "loading")) - self._arc) * 0.12
        self._shown += (self.loaded - self._shown) * 0.08
        colour = {"off": FAINT, "error": FAULT}.get(self.state, ICE if self.state in _LIT or self.state == "listening" else MUTED)
        self._colour = mix(self._colour, QColor(colour), 0.12)
        if not still:
            self._time += dt
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre, r = QPointF(self.width() / 2, self.height() / 2), self.RADIUS + 2.5 * self._level * (self.state == "speaking")
        if self._light > 0.02:  # light that falls from the ring onto the panel
            glow, colour = QRadialGradient(centre, r + 22), QColor(ICE)
            edge = r / (r + 22)
            for at, alpha in ((0.0, 0.05), (edge - 0.02, 0.10), (edge + 0.02, 0.16), (1.0, 0.0)):
                colour.setAlphaF(alpha * self._light)
                glow.setColorAt(at, colour)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(centre, r + 22, r + 22)
        ring = QColor(self._colour)
        ring.setAlphaF(0.45 + 0.4 * self._light)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(ring, 1.4))
        painter.drawEllipse(centre, r, r)
        if self._arc > 0.02:  # loading fills the outer arc, thinking lets it travel
            colour = QColor(ICE)
            colour.setAlphaF(self._arc)
            painter.setPen(QPen(colour, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            outer = QRectF(centre.x() - r - 7, centre.y() - r - 7, 2 * r + 14, 2 * r + 14)
            if self.state == "loading":
                painter.drawArc(outer, 90 * 16, -int(max(0.02, self._shown) * 360 * 16))
            else:
                painter.drawArc(outer, int(-self._time * 200 * 16) % 5760, 70 * 16)
        self._line(painter, centre, r)

    def _line(self, painter: QPainter, centre: QPointF, r: float) -> None:
        reach, path = r - 14, QPainterPath()
        steps = 72
        for i in range(steps + 1):
            u = i / steps * 2 - 1
            t = self._time
            wave = math.sin(u * 7 + t * 6.5) + 0.6 * math.sin(u * 13 - t * 9) + 0.35 * math.sin(u * 23 + t * 12)
            calm = 0.0 if self.state == "off" else 1.0 + 0.4 * math.sin(t * 1.6)
            y = wave * (1 - u * u) ** 1.5 * (0.7 * calm + self._level * r * 0.36)
            point = QPointF(centre.x() + u * reach, centre.y() + y)
            path.moveTo(point) if i == 0 else path.lineTo(point)
        painter.setPen(QPen(self._colour, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)
