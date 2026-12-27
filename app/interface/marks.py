"""What Focus draws over the screen to show something: a circle, a box, a line below, an arrow, or words in large letters. It catches no mouse and
takes no keyboard. A mark goes when the user clears it, when Focus clicks, or after a while."""
import ctypes
import time
from ctypes import wintypes

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from app.interface import look
from app.interface.look import font

STAYS, LEAVES, DRAWN = 25.0, 0.25, 0.32  # seconds
INK = "#8EC2FF"
COLOURS = {"white": "#FFFFFF", "red": "#FF5A52", "orange": "#FF9F43", "yellow": "#FFD84D", "green": "#4CD97B", "blue": "#5AA9FF", "purple": "#B18CFF", "pink": "#FF8AC2"}


class Marks(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Focus marks")
        self.marks: list[tuple[dict, float]] = []  # (what, since when)
        self._ends, self._place = 0.0, (0, 0)
        self._timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._advance)

    def put(self, what: dict | None) -> None:
        """None clears it. Questions ("?") and words stand alone, and other marks add up."""
        now = time.perf_counter()
        if what is None:
            if self.marks:
                self._ends = min(self._ends, now + LEAVES)
                self._timer.start(16)
            return
        if self._ends - now < LEAVES or what["how"] == "text" or what.get("text") == "?" or any(m["how"] == "text" or m.get("text") == "?" for m, _ in self.marks):
            self.marks = []
        self.marks.append((what, now))
        self._ends = now + STAYS
        self._cover(what.get("box"))
        self.raise_()
        self._timer.start(16)
        self.update()

    def _cover(self, box) -> None:
        """Lie over the screen that the mark is on, in pixels as Windows counts them."""
        user, area = ctypes.windll.user32, (wintypes.DWORD * 10)()
        area[0] = 40
        user.MonitorFromPoint.restype = ctypes.c_void_p
        point = wintypes.POINT(box[0] + box[2] // 2, box[1] + box[3] // 2) if box else wintypes.POINT(0, 0)
        if not box:
            user.GetCursorPos(ctypes.byref(point))
        user.GetMonitorInfoW(ctypes.c_void_p(user.MonitorFromPoint(point, 2)), area)
        left, top, right, bottom = (ctypes.c_long(v).value for v in area[1:5])
        self._place = left, top
        if not self.isVisible():
            self.show()
        user.SetWindowPos(wintypes.HWND(int(self.winId())), wintypes.HWND(-1), left, top, right - left, bottom - top, 0x0010)

    def _advance(self) -> None:
        now = time.perf_counter()
        if now > self._ends:
            self._timer.stop()
            self.marks = []
            self.hide()
            return
        self.update()
        if self.marks and now - self.marks[-1][1] > DRAWN and self._ends - now > LEAVES:  # nothing moves until it leaves
            self._timer.start(round(1000 * (self._ends - now - LEAVES)) + 1)
        else:
            self._timer.start(16)

    def paintEvent(self, _event) -> None:
        painter, now = QPainter(self), time.perf_counter()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(max(0.0, min(1.0, (self._ends - now) / LEAVES)))
        for what, since in self.marks:
            part = 1.0 if not look.animations_on() else min(1.0, (now - since) / DRAWN)
            self._words(painter, what, part) if what["how"] == "text" else self._mark(painter, what, 1 - (1 - part) ** 3)

    def _mark(self, painter: QPainter, what: dict, part: float) -> None:
        ratio, (left, top) = self.devicePixelRatioF(), self._place
        x, y, w, h = what["box"]
        box, how = QRectF((x - left) / ratio, (y - top) / ratio, w / ratio, h / ratio), what["how"]
        path = QPainterPath()
        if how == "underline":
            path.moveTo(box.left(), box.bottom() + 4)
            path.lineTo(box.left() + box.width() * part, box.bottom() + 4)
        elif how == "box":
            path.addRoundedRect(box.adjusted(-6, -6, 6, 6), 8, 8)
            painter.setOpacity(painter.opacity() * part)
        elif how == "arrow":
            side = 1 if box.left() > 110 else -1  # from the left if there is room
            tip = QPointF((box.left() if side > 0 else box.right()) - side * 6, box.center().y())
            tail = QPointF(tip.x() - side * 80, tip.y() + (46 if tip.y() < 90 else -46))
            tip = tail + (tip - tail) * part
            path.moveTo(tail)
            path.quadTo(QPointF(tail.x() + side * 20, tip.y()), tip)
            path.moveTo(tip + QPointF(-side * 14, -9))
            path.lineTo(tip)
            path.lineTo(tip + QPointF(-side * 14, 9))
        else:
            ring = box.adjusted(-0.12 * box.width() - 8, -0.12 * box.height() - 8, 0.12 * box.width() + 8, 0.12 * box.height() + 8)
            path.arcMoveTo(ring, 100)
            path.arcTo(ring, 100, -360 * part)
            box = ring
        for wide, colour, alpha in ((7.0, "#0B2A4A", 90), (3.2, INK, 255)):  # the dark one keeps it visible on white
            ink = QColor(colour)
            ink.setAlpha(alpha)
            painter.setPen(QPen(ink, wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

    def _words(self, painter: QPainter, what: dict, part: float) -> None:
        room, size = QRectF(self.rect()).adjusted(0.1 * self.width(), 0.1 * self.height(), -0.1 * self.width(), -0.22 * self.height()), 64
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        while size > 18 and not room.contains(QRectF(QFontMetrics(font(size, 700)).boundingRect(room.toRect(), int(flags), what["text"]))):
            size -= 4
        painter.setFont(font(size, 700))
        painter.setOpacity(painter.opacity() * part)
        lines = QRectF(QFontMetrics(painter.font()).boundingRect(room.toRect(), int(flags), what["text"])).adjusted(-36, -20, 36, 20)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(10, 14, 22, 170))
        painter.drawRoundedRect(lines, 26, 26)
        painter.setPen(QColor(COLOURS.get(what.get("colour", ""), "#FFFFFF")))
        painter.drawText(room, int(flags), what["text"])
