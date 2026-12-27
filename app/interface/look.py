"""Colours, type and motion that the whole interface shares."""
import ctypes
import math
from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton

GROUND, EDGE, OVER = "#1D1E22", "#3A3C43", "#35373F"  # menus, which are not glass
TEXT, MUTED = "#F5F6F8", "#A9ADB6"
ICE = "#7CC0FA"


@dataclass(frozen=True)
class Ink:
    """What is written on the glass. Dark glass takes white ink, and glass over a white page takes black."""

    text: str
    muted: str
    fault: str
    base: tuple[int, int, int]  # fills and lines are this colour, thinned out

    def thin(self, alpha: int) -> QColor:
        return QColor(*self.base, alpha)

    def css(self, alpha: int) -> str:
        return f"rgba({self.base[0]}, {self.base[1]}, {self.base[2]}, {alpha})"


WHITE = Ink("#FFFFFF", "#D3D7DE", "#FFC2AE", (255, 255, 255))
BLACK = Ink("#0E1014", "#3B404A", "#8E2A12", (0, 0, 0))
ink = WHITE  # the one in use. The panel changes it
# Segoe Fluent Icons come with Windows 11, Segoe MDL2 Assets with Windows 10
SETTINGS, MIC, MIC_OFF, BACK, CLOSE, BIN, MEMORY, COWORKER = "\ue713", "\ue720", "\uec54", "\ue72b", "\ue711", "\ue74d", "\ue82d", "\ue943"
UNDO, CLOUD = "\ue7a7", "\ue753"
RULES = "\ue8fd"  # a bulleted list: the user's standing instructions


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


def _ink(widget) -> Ink:
    """The ink of the sheet that a widget lies on."""
    return getattr(widget.window(), "ink", ink)


class Icon(QAbstractButton):
    """A quiet icon. It answers on the press, not on the release."""

    def __init__(self, glyph: str, name: str, size: int = 34, points: float = 11):
        super().__init__()
        self._font = QFont()
        self._font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        self._font.setPointSizeF(points)
        self._size, self._there = size, 1.0
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_as(glyph, name)

    def appear(self, there: float) -> None:
        """From 0, gone, to 1. It takes its room little by little, so that nothing beside it jumps."""
        if there != self._there:
            self._there = there
            self.setVisible(there > 0)
            self.setFixedWidth(max(1, round(self._size * there)))
            self.update()

    def show_as(self, glyph: str, name: str) -> None:
        self.glyph = glyph
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(self._there**2)
        if self._there == 1 and (self.underMouse() or self.hasFocus() or self.isDown()):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_ink(self).thin(46 if self.isDown() else 26))
            painter.drawEllipse(self.rect())
        if self.isDown():
            painter.translate(self.rect().center())
            painter.scale(0.93, 0.93)
            painter.translate(-self.rect().center())
        painter.setFont(self._font)
        painter.setPen(QColor(_ink(self).text if self.underMouse() else _ink(self).muted))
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
        painter.setPen(QColor(ink.text) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(mix(ink.thin(60), QColor("#2F7BEA"), at))
        painter.drawRoundedRect(QRectF(0.5, 1.5, 39, 21), 10.5, 10.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(3 + 17 * at, 4, 16, 16))


class MainButton(QAbstractButton):
    """The small round button in the bar: the microphone, or a stop while LUK thinks or speaks."""

    def __init__(self):
        super().__init__()
        self._font = QFont()
        self._font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        self._font.setPointSizeF(11)
        self.kind = "mic"
        self.setFixedSize(34, 34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def show_as(self, kind: str, name: str) -> None:
        self.kind = kind
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre, ink = QRectF(self.rect()).center(), _ink(self)
        painter.translate(centre)
        if self.isDown():
            painter.scale(0.92, 0.92)
        painter.setPen(QPen(ink.thin(200), 1.5) if self.hasFocus() else Qt.PenStyle.NoPen)
        circle = QRectF(-16, -16, 32, 32)
        painter.setBrush(QColor(ink.text) if self.kind == "stop" else ink.thin(56 if self.underMouse() else 30))
        painter.drawEllipse(circle)
        if self.kind != "stop":
            painter.setFont(self._font)
            painter.setPen(QColor(ink.text if self.kind == "mic" else ink.muted))
            painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, MIC if self.kind == "mic" else MIC_OFF)
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(BLACK.text if ink is WHITE else WHITE.text))
        painter.drawRoundedRect(QRectF(-5, -5, 10, 10), 2.5, 2.5)
