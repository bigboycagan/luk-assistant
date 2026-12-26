"""Colours, type and motion that the whole interface shares."""
import ctypes
import math

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QAbstractButton

GROUND, RAISED, EDGE = "#0C1116", "#141B21", "#212B33"
TEXT, MUTED, FAINT = "#E8EDF0", "#8B98A3", "#56636D"
ICE, FAULT = "#8CCBEA", "#E3A48F"
# Segoe Fluent Icons come with Windows 11, Segoe MDL2 Assets with Windows 10
SETTINGS, MIC, MIC_OFF, BACK, CLOSE, BIN, MEMORY = "\ue713", "\ue720", "\uec54", "\ue72b", "\ue711", "\ue74d", "\ue82d"


def font(size: float, weight: int = 400, display: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI Variable Display" if display else "Segoe UI Variable Text", "Segoe UI"])
    f.setPointSizeF(size)
    f.setWeight(QFont.Weight(weight))
    if display:
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 99)
    return f


def animations_on() -> bool:
    """The user's choice in the Windows accessibility settings."""
    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


def mix(a: QColor, b: QColor, share: float) -> QColor:
    return QColor.fromRgbF(*(x + (y - x) * share for x, y in zip(a.getRgbF(), b.getRgbF())))


class Spring:
    """Critically damped: it settles without overshoot, and a new target in the middle keeps the speed."""

    def __init__(self, value: float, response: float = 0.35):
        self.value = self.target = value
        self.speed, self._omega = 0.0, 2 * math.pi / response

    def step(self, dt: float) -> bool:
        """Move on by dt seconds. False when it rests."""
        distance, decay = self.value - self.target, math.exp(-self._omega * dt)
        pull = self.speed + self._omega * distance
        self.value = self.target + (distance + pull * dt) * decay
        self.speed = (self.speed - self._omega * pull * dt) * decay
        if abs(self.value - self.target) < 0.001 and abs(self.speed) < 0.01:
            self.value, self.speed = self.target, 0.0
            return False
        return True


class Icon(QAbstractButton):
    """A quiet icon. It answers on the press, not on the release."""

    def __init__(self, glyph: str, name: str, size: int = 34, points: float = 11):
        super().__init__()
        self._font = QFont()
        self._font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        self._font.setPointSizeF(points)
        self.colour = MUTED
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_as(glyph, name)

    def show_as(self, glyph: str, name: str, colour: str = MUTED) -> None:
        self.glyph, self.colour = glyph, colour
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse() or self.hasFocus() or self.isDown():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 30 if self.isDown() else 15))
            painter.drawEllipse(self.rect())
        if self.isDown():
            painter.translate(self.rect().center())
            painter.scale(0.93, 0.93)
            painter.translate(-self.rect().center())
        painter.setFont(self._font)
        painter.setPen(QColor(TEXT if self.underMouse() and self.colour == MUTED else self.colour))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.glyph)


class Switch(QAbstractButton):
    def __init__(self, on: bool, name: str):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setAccessibleName(name)
        self.setFixedSize(40, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._at = Spring(float(on), 0.25)
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._move)
        self.toggled.connect(self._toggled)

    def _toggled(self, on: bool) -> None:
        self._at.target = float(on)
        if animations_on():
            self._timer.start()
        else:
            self._at.value = self._at.target
            self.update()

    def _move(self) -> None:
        if not self._at.step(0.016):
            self._timer.stop()
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        at = self._at.value
        painter.setPen(QColor(ICE) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(mix(QColor("#2A353E"), QColor("#4C9CC4"), at))
        painter.drawRoundedRect(QRectF(0.5, 1.5, 39, 21), 10.5, 10.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(TEXT))
        painter.drawEllipse(QRectF(3 + 17 * at, 4, 16, 16))
