"""A ring that closes in on the place where Focus clicks, so that the user sees what it does. It catches no mouse and takes no keyboard."""
import ctypes
import time
from ctypes import wintypes

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from app.interface import look

SIZE, TAKES = 96, 0.42


class Ring(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(SIZE, SIZE)
        self._begun = 0.0
        self._timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._advance)

    def point(self, x: int, y: int) -> None:
        """x and y are pixels of the screen, as Windows counts them."""
        self._begun = time.perf_counter()
        self.show()
        side = round(SIZE * self.devicePixelRatioF())
        ctypes.windll.user32.SetWindowPos(wintypes.HWND(int(self.winId())), wintypes.HWND(-1), x - side // 2, y - side // 2, 0, 0, 0x0001 | 0x0010)
        self._timer.start()
        self.update()

    def _advance(self) -> None:
        if time.perf_counter() - self._begun > TAKES:
            self._timer.stop()
            self.hide()
        self.update()

    def paintEvent(self, _event) -> None:
        part = min(1.0, (time.perf_counter() - self._begun) / TAKES)
        near = 1 - (1 - part) ** 3
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre, radius = QPointF(SIZE / 2, SIZE / 2), 16.0 if not look.animations_on() else 42 - 27 * near
        strength = min(1.0, 4 * part + 0.3, 3.2 * (1 - part))
        for wide, colour, alpha in ((5.0, "#0B2A4A", 60), (2.4, "#8EC2FF", 255)):  # the dark one keeps it visible on white
            ink = QColor(colour)
            ink.setAlpha(round(alpha * max(0.0, strength)))
            painter.setPen(QPen(ink, wide))
            painter.drawEllipse(centre, radius, radius)
