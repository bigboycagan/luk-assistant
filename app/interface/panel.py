"""LUK's panel. It floats above other windows while it is open, and does nothing at all while it is hidden."""
import ctypes
import time

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.interface import look
from app.interface.look import EDGE, FAULT, GROUND, ICE, MUTED, RAISED, TEXT, Icon, Spring, font
from app.interface.lens import Lens
from app.interface.pages import MemoryPage, SettingsPage
from app.interface.words import words
from app.memory.store import Store

WIDTH, HEIGHT, SHADE, CORNER = 392, 480, 26, 20  # SHADE is the room for the shadow around the panel
STYLE = f"""
QLabel {{ color: {TEXT}; background: transparent; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #2C3841; border-radius: 3px; min-height: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QLineEdit {{ color: {TEXT}; background: {RAISED}; border: 1px solid {EDGE}; border-radius: 19px; padding: 0 16px; min-height: 36px; selection-background-color: #2F6C8C; }}
QLineEdit:focus {{ border-color: #3E6E86; }}
QPushButton {{ color: {TEXT}; background: {RAISED}; border: 1px solid {EDGE}; border-radius: 15px; padding: 0 18px; min-height: 28px; }}
QPushButton:hover, QPushButton:focus {{ border-color: #3E6E86; }}
QPushButton:pressed {{ background: #0F1519; }}
QPushButton[main="true"] {{ color: #08212D; background: {ICE}; border-color: {ICE}; }}
QPushButton[main="true"]:pressed {{ background: #6FB3D4; }}
QToolTip {{ color: {TEXT}; background: {RAISED}; border: 1px solid {EDGE}; padding: 4px 8px; }}
"""


class TalkPage(QWidget):
    """The lens, the state, the last exchange, and a line to type in."""

    def __init__(self, shell, w: dict[str, str]):
        super().__init__()
        self._shell, self._w = shell, w
        self.lens = Lens()
        self.status = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.status.setFont(font(16, 350, display=True))
        self.hint = QLabel(alignment=Qt.AlignmentFlag.AlignCenter, wordWrap=True)
        self.hint.setFont(font(9.5))
        self.you, self.reply = self._line(10.5, MUTED), self._line(12, TEXT)
        self.reply.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        exchange = QWidget()
        lines = QVBoxLayout(exchange)
        lines.setContentsMargins(26, 4, 20, 4)
        lines.setSpacing(6)
        lines.addWidget(self.you)
        lines.addWidget(self.reply)
        lines.addStretch()
        self.talk = QScrollArea(widgetResizable=True)
        self.talk.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.talk.setWidget(exchange)
        self.talk.verticalScrollBar().rangeChanged.connect(lambda _low, high: self.talk.verticalScrollBar().setValue(high))

        self.choice = QWidget()
        buttons = QHBoxLayout(self.choice)
        buttons.setContentsMargins(26, 6, 26, 0)
        for label, yes in ((w["yes"], True), (w["no"], False)):
            button = QPushButton(label)
            button.setFont(font(10.5, 600 if yes else 400))
            button.setProperty("main", yes)
            button.clicked.connect(lambda _=False, y=yes: shell.service.answer(y))
            buttons.addWidget(button)
        buttons.addStretch()

        self.input = QLineEdit(placeholderText=w["type"])
        self.input.setFont(font(10.5))
        self.input.returnPressed.connect(self._send)
        self.mic = Icon(look.MIC, "", 38, 12)
        self.mic.clicked.connect(lambda: shell.set_listening(not shell.service.listening))
        bottom = QHBoxLayout()
        bottom.setContentsMargins(20, 10, 16, 18)
        bottom.setSpacing(6)
        bottom.addWidget(self.input)
        bottom.addWidget(self.mic)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.lens)
        layout.addWidget(self.status)
        layout.addSpacing(3)
        layout.addWidget(self.hint)
        layout.addSpacing(14)
        layout.addWidget(self.talk, 1)
        layout.addWidget(self.choice)
        layout.addLayout(bottom)

    @staticmethod
    def _line(size: float, colour: str) -> QLabel:
        label = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        label.setFont(font(size))
        label.setStyleSheet(f"color: {colour};")
        return label

    def _send(self) -> None:
        text = self.input.text().strip()
        if text and "ears" not in self._shell.service.loading:
            self.input.clear()
            self._shell.service.type(text)

    def refresh(self) -> None:
        shell, service, w = self._shell, self._shell.service, self._w
        loading, claps = service.loading, service.settings.clap_activation
        state, hint = shell.state, ""
        if state in ("asleep", "listening", "hearing", "loading"):
            if not service.listening:
                state, hint = "off", w["off_hint"]
            elif service.mic_problem:
                state, hint = "off", service.mic_problem
            elif "ears" in loading:
                state = "loading"
        if state == "asleep":
            hint = w["asleep_claps" if claps else "asleep"]
        if shell.problem:
            state, hint = "error", shell.problem
        elif loading:
            hint = w["still"].format(", ".join(w["hearing_part" if p == "hearing" else p] for p in loading))
        elif not hint and shell.notice:
            hint = w[shell.notice]
        # At rest the name says enough. The hint below tells how to call
        self.status.setText("LUK" if state == "asleep" else w["no_mic"] if service.mic_problem and state == "off" else w[state])
        self.status.setStyleSheet(f"color: {FAULT if state == 'error' else TEXT};")
        self.hint.setText(hint)
        self.hint.setStyleSheet(f"color: {MUTED}; padding: 0 26px;")
        self.lens.state = "loading" if loading and state == "asleep" else state
        self.lens.loaded = 1 - len(loading) / 4
        self.you.setText(shell.user)
        self.you.setVisible(bool(shell.user))
        self.reply.setText(shell.question if shell.question and not shell.reply else shell.reply)
        self.choice.setVisible(bool(shell.question))
        on = service.listening
        self.mic.show_as(look.MIC if on else look.MIC_OFF, w["mute" if on else "unmute"], ICE if on else MUTED)


class Panel(QWidget):
    def __init__(self, shell):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
        self._shell, self._w = shell, words("en")
        self.page = "talk"
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("LUK")
        self.setStyleSheet(STYLE)
        self.setFixedSize(WIDTH + 2 * SHADE, HEIGHT + 2 * SHADE)
        self._ground: QPixmap | None = None
        self._place = Store("panel", {})
        self._home, self._grab, self._moved = QPoint(), None, False
        self._open, self._push = Spring(0.0, 0.32), Spring(0.0, 0.36)  # shown or hidden, and first or second page
        self._clock, self._still = 0.0, not look.animations_on()

        self._body = QWidget(self)
        self._body.setGeometry(SHADE, SHADE, WIDTH, HEIGHT)
        self.title = QLabel("")
        self.title.setFont(font(12, 600))
        self.back = Icon(look.BACK, self._w["back"])
        self.back.clicked.connect(lambda: self.show_page("talk"))
        self.memory = Icon(look.MEMORY, self._w["memory"])
        self.memory.clicked.connect(lambda: self.show_page("memory"))
        self.settings = Icon(look.SETTINGS, self._w["settings"])
        self.settings.clicked.connect(lambda: self.show_page("settings"))
        hide = Icon(look.CLOSE, self._w["hide"], points=9)
        hide.clicked.connect(self.dismiss)
        head = QWidget(self._body)
        head.setGeometry(0, 0, WIDTH, 52)
        top = QHBoxLayout(head)
        top.setContentsMargins(12, 10, 12, 4)
        top.setSpacing(2)
        for widget in (self.back, self.title):
            top.addWidget(widget)
        top.addStretch()
        for widget in (self.memory, self.settings, hide):
            top.addWidget(widget)

        self._view = QWidget(self._body)  # clips the pages while they slide
        self._view.setGeometry(1, 52, WIDTH - 2, HEIGHT - 53)
        self._first = TalkPage(shell, self._w)
        self._first.setParent(self._view)
        self._first.resize(self._view.size())
        self._second: QWidget | None = None
        QShortcut(QKeySequence("Escape"), self, self._escape)
        QShortcut(QKeySequence("Ctrl+M"), self, self._first.mic.click)
        self._timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._advance)
        self._head()
        self._first.refresh()

    # Showing and hiding

    def open(self, page: str = "talk") -> None:
        """Rise from the tray's corner, or from where the user left the panel."""
        if not self.isVisible():
            self._still = not look.animations_on()
            self._home = self._resting_place()
            self._push.value = self._push.target
            self.show_page(page, slide=False)
            self._place_window()
            self.show()
            self._clock = time.perf_counter()
            self._timer.start()
        elif page != self.page:
            self.show_page(page)
        self._open.target = 1.0
        self.raise_()
        self.activateWindow()
        ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(int(self.winId())))
        self._first.input.setFocus()

    def dismiss(self) -> None:
        self._open.target = 0.0

    def closeEvent(self, event) -> None:
        event.ignore()  # Alt+F4 only hides, like the cross
        self.dismiss()

    def _resting_place(self) -> QPoint:
        whole = QRect(QPoint(0, 0), self.size())
        if saved := self._place.value.get("at"):
            whole.moveTopLeft(QPoint(*saved))
            if any(s.availableGeometry().contains(whole.adjusted(SHADE, SHADE, -SHADE, -SHADE)) for s in QApplication.screens()):
                return whole.topLeft()
        free = QApplication.primaryScreen().availableGeometry()
        return QPoint(free.right() - self.width() + SHADE - 11, free.bottom() - self.height() + SHADE - 11)

    def _place_window(self) -> None:
        shown = min(1.0, max(0.0, self._open.value))
        self.setWindowOpacity(shown)
        self.move(self._home + QPoint(0, 0 if self._still else round((1 - shown) * 22)))

    def _advance(self) -> None:
        now = time.perf_counter()
        dt, self._clock = min(0.05, now - self._clock), now
        if self._open.value != self._open.target:
            self._open.step(dt)
            if self._grab is None:
                self._place_window()
            if self._open.value == self._open.target == 0.0:
                self._timer.stop()  # hidden: no more work
                self.hide()
                return
        if self._push.value != self._push.target:
            if self._still:
                self._push.value = self._push.target
            self._push.step(dt)
            self._lay_pages()
        if self._push.value < 1:
            self._first.lens.advance(dt, *self._shell.service.levels(), self._still)

    # Pages

    def show_page(self, page: str, slide: bool = True) -> None:
        self.page = page
        if page != "talk":
            if self._second:
                self._second.deleteLater()
            self._second = {"memory": MemoryPage, "settings": SettingsPage}[page](self._shell, self._w)
            self._second.setParent(self._view)
            self._second.resize(self._view.size())
            self._second.show()
        self._push.target = float(page != "talk")
        if not slide:
            self._push.value = self._push.target
        self._head()
        self._lay_pages()
        if page == "talk":
            self._first.input.setFocus()

    def _head(self) -> None:
        deep = self.page != "talk"
        self.title.setText(self._w[self.page] if deep else "")
        self.back.setVisible(deep)
        self.memory.setVisible(not deep)
        self.settings.setVisible(not deep)

    def _lay_pages(self) -> None:
        """The second page comes from the right, and the first gives way a little."""
        at, width = self._push.value, self._view.width()
        self._first.move(round(-0.3 * width * at), 0)
        self._first.setVisible(at < 1)
        if self._second:
            self._second.move(round(width * (1 - at)), 0)
            if at == 0.0 == self._push.target:
                self._second.deleteLater()
                self._second = None

    def refresh(self, _kind: str = "") -> None:
        self._first.refresh()

    def _escape(self) -> None:
        if self._shell.state in ("speaking", "thinking"):
            self._shell.service.interrupt()
        elif self.page != "talk":
            self.show_page("talk")
        else:
            self.dismiss()

    # Moving the panel

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._grab, self._moved = event.globalPosition().toPoint() - self.pos(), False

    def mouseMoveEvent(self, event) -> None:
        if self._grab is not None:
            self.move(event.globalPosition().toPoint() - self._grab)
            self._moved = True

    def mouseReleaseEvent(self, _event) -> None:
        self._grab = None
        if self._moved:
            self._home, self._moved = self.pos(), False
            self._place.set({"at": [self._home.x(), self._home.y()]})

    def paintEvent(self, _event) -> None:
        ratio = self.devicePixelRatioF()
        if not self._ground or self._ground.devicePixelRatio() != ratio:
            self._ground = self._paint_ground(ratio)
        QPainter(self).drawPixmap(0, 0, self._ground)

    def _paint_ground(self, ratio: float) -> QPixmap:
        """Panel and shadow, painted once."""
        image = QPixmap(self.size() * ratio)
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        body = QRectF(SHADE, SHADE, WIDTH, HEIGHT)
        for spread in range(SHADE - 6, 0, -1):
            painter.setBrush(QColor(0, 0, 0, 5))
            painter.drawRoundedRect(body.adjusted(-spread, -spread + 5, spread, spread + 5), CORNER + spread, CORNER + spread)
        painter.setBrush(QColor(GROUND))
        painter.setPen(QPen(QColor(EDGE), 1))
        painter.drawRoundedRect(body.adjusted(0.5, 0.5, -0.5, -0.5), CORNER, CORNER)
        path = QPainterPath()  # light on the upper edge
        path.moveTo(SHADE + CORNER, SHADE + 0.5)
        path.lineTo(SHADE + WIDTH - CORNER, SHADE + 0.5)
        painter.setPen(QPen(QColor("#33424D"), 1))
        painter.drawPath(path)
        painter.end()
        return image
