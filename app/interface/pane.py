"""A sheet of clear glass with a shadow, on a transparent window. LUK's bar and the bar of Focus are made of it."""
import ctypes
from ctypes import wintypes

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from app.interface import look
from app.interface.glass import Backdrop, Glass, View, allowed

def take_keyboard(handle: int) -> bool:
    """Bring one of LUK's windows to the front, so that the user can type into it. Windows sometimes refuses, for example while the
    taskbar is in front. Then it works for a program that shares its input with the one in front, which lasts for a moment only."""
    user, kernel, window = ctypes.WinDLL("user32"), ctypes.windll.kernel32, wintypes.HWND(handle)
    user.GetForegroundWindow.restype = wintypes.HWND
    if user.GetForegroundWindow() == handle or user.SetForegroundWindow(window) and user.GetForegroundWindow() == handle:
        return True
    there, here = user.GetWindowThreadProcessId(wintypes.HWND(user.GetForegroundWindow()), None), kernel.GetCurrentThreadId()
    joined = there and there != here and user.AttachThreadInput(here, there, True)
    try:
        user.BringWindowToTop(window)
        user.SetForegroundWindow(window)
    finally:
        if joined:
            user.AttachThreadInput(here, there, False)
    return user.GetForegroundWindow() == handle


ROW = 52  # height of a bar
SHADE, CORNER = 30, 26  # SHADE is the room for the shadow around the glass


class Pane(QWidget):
    """The one who inherits has _body, a widget where the glass is, and keeps _spot, the same in pixels of the screen."""

    seen = Signal(object)  # a new View of what is behind the glass
    waits = 90  # how dense the sheet is before the first view is there

    def __init__(self, flags):
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._shadow: QPixmap | None = None
        self._backdrop: Backdrop | None = None
        self._behind: View | None = None  # what is behind the glass
        self._view: QImage | None = None  # and how it looks through it
        self._glass, self._spot, self._drawn = Glass(), None, None  # where the glass is, in pixels of the screen, and what was drawn last
        self._clear = 0.0  # how far the view through the glass has appeared
        self.seen.connect(self._see)

    @property
    def ink(self) -> look.Ink:
        return look.ink

    def _there(self, _body: QRectF) -> float:
        """How much of the glass there is."""
        return 1.0

    def _thick(self) -> float:
        """1 makes it a calm dark sheet."""
        return 0.0

    def _most(self) -> tuple[int, int]:
        raise NotImplementedError

    def _inked(self, ink: look.Ink) -> None:
        """What is written on it has to be in this ink now."""

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(self._body.geometry())
        there = self._there(body)
        if there <= 0:
            return
        painter.setOpacity(there)
        self._paint_shadow(painter, body)
        edge, white = body.adjusted(0.5, 0.5, -0.5, -0.5), self.ink is look.WHITE
        shape = QPainterPath()
        shape.addRoundedRect(edge, CORNER, CORNER)
        if self._clear < 1:  # without a view it is a dark sheet, and only a breath of it while the first view is on its way
            waiting = self._backdrop and not self._backdrop.failed
            painter.fillPath(shape, QColor(34, 35, 39, round((self.waits if waiting else 250) * (1 - self._clear))))
        if self._view:
            painter.save()
            painter.setOpacity(there * self._clear)
            painter.setClipPath(shape)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(body, self._view)
            painter.restore()
        if (thick := self._thick()) > 0:
            painter.fillPath(shape, QColor(27, 28, 32, round(252 * min(1.0, thick * 1.6))))
        # The upper edge catches light, and so do two opposite corners of the rim
        sheen = QLinearGradient(body.left(), body.top(), body.left(), body.top() + ROW)
        for at, alpha in ((0, 34), (0.35, 10), (1, 0)):
            sheen.setColorAt(at, QColor(255, 255, 255, alpha if white else alpha * 3))
        painter.fillPath(shape, sheen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if not white:  # a white rim needs a fine line around it on a white page
            painter.setPen(QPen(QColor(0, 0, 0, 38), 1))
            painter.drawRoundedRect(body.adjusted(-0.5, -0.5, 0.5, 0.5), CORNER + 1, CORNER + 1)
        slope = min(body.height(), 2 * ROW)
        near = QLinearGradient(body.left(), body.top(), body.left() + slope * 1.6, body.top() + slope)
        far = QLinearGradient(body.right() - slope * 1.6, body.bottom() - slope, body.right(), body.bottom())
        for light, stops in ((near, ((0, 200), (0.45, 62), (1, 44))), (far, ((0, 0), (0.55, 0), (1, 150)))):
            for at, alpha in stops:
                light.setColorAt(at, QColor(255, 255, 255, alpha))
            painter.setPen(QPen(light, 1.2))
            painter.drawRoundedRect(edge, CORNER, CORNER)

    def _paint_shadow(self, painter: QPainter, body: QRectF) -> None:
        """One small picture of the shadow, whose corners stay and whose middle stretches to any size."""
        ratio, side = self.devicePixelRatioF(), SHADE + CORNER
        if not self._shadow or self._shadow.width() != round((2 * side + 2) * ratio):
            self._shadow = self._draw_shadow(2 * side + 2, ratio)
        outer = body.adjusted(-SHADE, -SHADE, SHADE, SHADE)
        xs, ys = ((outer.left(), outer.left() + side, outer.right() - side, outer.right()), (outer.top(), outer.top() + side, outer.bottom() - side, outer.bottom()))
        cut = (0, side * ratio, (side + 2) * ratio, (2 * side + 2) * ratio)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)  # or the nine pieces show their seams
        for i in range(3):
            for j in range(3):
                painter.drawPixmap(QRectF(xs[i], ys[j], xs[i + 1] - xs[i], ys[j + 1] - ys[j]), self._shadow,
                                   QRectF(cut[i], cut[j], cut[i + 1] - cut[i], cut[j + 1] - cut[j]))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    @staticmethod
    def _draw_shadow(size: int, ratio: float) -> QPixmap:
        image = QPixmap(round(size * ratio), round(size * ratio))
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(ratio, ratio)
        painter.setPen(Qt.PenStyle.NoPen)
        body = QRectF(SHADE, SHADE, size - 2 * SHADE, size - 2 * SHADE)
        reach = SHADE - 7
        for spread in range(reach, -7, -1):  # it fades out instead of ending in an edge
            painter.setBrush(QColor(2, 6, 16, round(7 * min(1.0, 1 - spread / reach) ** 1.4)))
            painter.drawRoundedRect(body.adjusted(-spread, -spread + 6, spread, spread + 6), CORNER + spread, CORNER + spread)
        painter.end()
        return image

    def _start_glass(self) -> None:
        if not self._backdrop and QApplication.platformName() == "windows" and allowed():
            self._backdrop = Backdrop(int(self.winId()), self.seen.emit, tuple(round(n * self.devicePixelRatioF()) for n in self._most()))

    def stop_glass(self) -> None:
        if self._backdrop:
            self._backdrop.stop()
        self._backdrop = self._view = self._behind = self._spot = self._drawn = None
        self._clear = 0.0

    def _see(self, view: View) -> None:
        if not self._backdrop:
            return  # it came after the bar closed
        self._behind, self._drawn = view, None
        self._look_through()
        self.update()

    def _look_through(self) -> None:
        """The glass at the place where it is now."""
        if not self._behind or not self._spot or min(self._spot[2:]) < 8 or self._drawn == self._spot:
            return
        self._drawn = self._spot
        seen = self._glass(self._behind, *self._spot, CORNER * self.devicePixelRatioF())
        self._view = QImage(seen.data, seen.shape[1], seen.shape[0], seen.strides[0], QImage.Format.Format_RGB32).copy()
        self._inked(look.WHITE if self._glass.dark else look.BLACK)
