"""How Focus looks. It is made once when LUK starts, so that it only has to appear.

Mostly it is a small sheet at the bottom of the screen that shows what it hears and does. That one takes neither the keyboard nor the mouse, so
the user stays in their own window. The other form is a bar to type into, with what fits below it.

In the bar everything works from the keyboard: type, choose with the arrows, Enter does it, Escape stops or closes. While a model works for Focus the
bar folds to one line, lets the mouse through, and Escape stops it from any program.
"""
import ctypes
import logging
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFontMetrics, QPainter
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from app.focus.finder import Item, front, go_to
from app.focus.icons import Icons
from app.interface import look, orb
from app.interface.look import Spring, font
from app.interface.orb import Orb
from app.interface.pane import ROW, SHADE, Pane, take_keyboard
from app.interface.words import words

TALK = 440  # width while it listens
WIDE, LINE, EDGE = 600, 42, 8  # width of the bar, height of a found line, and the space around them
MOST = 7  # lines
REPLY = 220  # the most that an answer opens
SHOWN = 4.5  # seconds that a result stays when the user has gone on working
_GLYPH = {"app": "\ue71d", "window": "\ue737", "file": "\ue8a5", "folder": "\ue8b7", "link": "\ue71b", "action": "\ue945", "do": "\ue724"}


class Found(QWidget):
    """The lines, painted in one go."""

    def __init__(self, bar):
        super().__init__(bar._body)
        self._bar, self.items, self.at = bar, [], 0
        self._big, self._small = font(11), font(9.5)
        self._glyphs = look.Icon("", "")._font
        self.icons = Icons(round(24 * bar.devicePixelRatioF()), bar.fresh_icons.emit)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def put(self, items: list[Item]) -> None:
        self.items, self.at = items, 0
        self.setAccessibleName(items[0].title if items else "")
        self.update()

    def move_by(self, step: int) -> None:
        if self.items:
            self.at = (self.at + step) % len(self.items)
            self.setAccessibleName(self.items[self.at].title)
            self.update()

    def _line(self, y: float) -> int | None:
        i = int((y - EDGE + 2) // LINE)
        return i if 0 <= i < len(self.items) else None

    def mouseMoveEvent(self, event) -> None:
        if (i := self._line(event.position().y())) is not None and i != self.at:
            self.at = i
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and (i := self._line(event.position().y())) is not None:
            self.at = i
            self._bar.act()

    def paintEvent(self, _event) -> None:
        painter, ink, w = QPainter(self), self._bar.ink, self._bar.words
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        for i, item in enumerate(self.items):
            line = QRectF(EDGE, EDGE - 2 + i * LINE, self.width() - 2 * EDGE, LINE - 2)
            if i == self.at:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(ink.thin(36))
                painter.drawRoundedRect(line, 13, 13)
            self._picture(painter, item, QPointF(line.left() + 24, line.center().y()), ink)
            about = w.get(f"f_{item.kind}", "") if item.kind not in ("file", "folder") else item.about
            painter.setFont(self._small)
            painter.setPen(QColor(ink.muted))
            measure = QFontMetrics(self._small)
            about = measure.elidedText(about, Qt.TextElideMode.ElideMiddle, 190)
            wide = measure.horizontalAdvance(about)
            painter.drawText(line.adjusted(0, 0, -14, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, about)
            painter.setFont(self._big)
            painter.setPen(QColor(ink.text))
            room = line.adjusted(48, -1, -28 - wide, -1)
            painter.drawText(room, Qt.AlignmentFlag.AlignVCenter, QFontMetrics(self._big).elidedText(item.title, Qt.TextElideMode.ElideRight, int(room.width())))

    def _picture(self, painter: QPainter, item: Item, centre: QPointF, ink) -> None:
        if item.kind == "place" and item.what in ("luk", "mark"):
            orb.paint(painter, centre, 11, orb.MARK if item.what == "mark" else orb.AWAKE, glyph="</>" if item.what == "mark" else "")
            return
        name = {"window": item.program, "app": f"shell:AppsFolder\\{item.what}", "file": item.what, "folder": item.what}.get(item.kind)
        if name and (image := self.icons.get(name)):
            painter.drawImage(QRectF(centre.x() - 12, centre.y() - 12, 24, 24), image)
            return
        painter.setFont(self._glyphs)
        painter.setPen(QColor(ink.muted))
        glyph = look.SETTINGS if item.kind == "place" else _GLYPH.get(item.kind, "")
        painter.drawText(QRectF(centre.x() - 14, centre.y() - 14, 28, 28), Qt.AlignmentFlag.AlignCenter, glyph)


class FocusBar(Pane):
    fresh_icons = Signal()
    found_files = Signal(str, object)
    stay = Signal(bool)  # whether Escape has to reach Focus from other programs
    waits = 236  # the user types from the first moment on, so the sheet is dense until the glass is there

    def __init__(self, shell):
        super().__init__(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
        self._shell, self.agent = shell, shell.service.focus
        self.words = words("en")
        self._ink = look.WHITE
        self.setWindowTitle("Focus")
        self.setFixedSize(WIDE + 2 * SHADE, ROW + MOST * LINE + 2 * EDGE + 2 * SHADE)
        self._body = QWidget(self)
        self._row = QWidget(self._body)
        self.orb = Orb(44)
        self.orb.state = "asleep"
        self.orb.setCursor(Qt.CursorShape.ArrowCursor)
        self.input = QLineEdit()
        self.input.setFont(font(13))
        self.input.setAccessibleName("Focus")
        self.input.setPlaceholderText(self.words["f_ask"])
        self.input.textEdited.connect(self._typed)
        self.input.installEventFilter(self)
        self.way_out = QLabel(self.words["f_stop"])  # no button: the mouse belongs to the other windows while Focus works
        self.way_out.setFont(font(9.5))
        self.way_out.setProperty("tone", "muted")
        line = QHBoxLayout(self._row)
        line.setContentsMargins(4, 0, 18, 0)
        line.setSpacing(6)
        for widget in (self.orb, self.input, self.way_out):
            line.addWidget(widget)
        line.setStretch(1, 1)
        self.found = Found(self)
        self.reply = QLabel(self._body, wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.reply.setFont(font(11))
        self.reply.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.choice = QWidget(self._body)
        buttons = QHBoxLayout(self.choice)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        for label, yes in ((self.words["yes"], True), (self.words["no"], False)):
            button = QPushButton(label)
            button.setFont(font(10.5, 600))
            button.setProperty("main", yes)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _=False, y=yes: self.agent.answer(y))
            buttons.addWidget(button)
        buttons.addStretch()
        self._open, self._tall = Spring(0.0, 0.2), Spring(0.0, 0.26)
        self.voice, self._wide = False, WIDE  # whether it listens, or waits for the keyboard
        self.is_open, self._still, self._clock = False, not look.animations_on(), 0.0
        self._state, self._asked_at, self._until = "off", 0.0, 0.0
        self._folded, self._through, self._home = False, False, QPoint()
        self._read = 0  # the last request whose answer is off the screen again
        self._before = 0  # the window that had the keyboard
        self.opened_in = 0.0  # milliseconds from the shortcut to the first picture, for the log and the tests
        self._begun = 0.0
        self._timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._advance)
        self._soon = QTimer(self, singleShot=True, interval=70)
        self._soon.timeout.connect(self._look_for_files)
        self.found_files.connect(self._add_files)
        self.fresh_icons.connect(self.found.update)
        self._write()
        self.winId()  # the window exists from now on

    # The glass

    @property
    def ink(self) -> look.Ink:
        return self._ink

    def _inked(self, ink: look.Ink) -> None:
        if ink is not self._ink:
            self._ink = ink
            self._write()

    def _write(self) -> None:
        from app.interface.panel import style

        ink = self._ink
        self.setStyleSheet(style(ink) + f"QLineEdit, QLineEdit:focus {{ background: transparent; border: none; padding: 0; placeholder-text-color: {ink.muted}; }}")

    @property
    def ear(self):
        return self._shell.service.ear

    def _most(self) -> tuple[int, int]:
        return WIDE, ROW + MOST * LINE + 2 * EDGE

    # Appearing and going

    def listen(self, came: str = "luk") -> bool:
        """Show that Focus hears the user. False if there is no microphone."""
        if not self.ear.on and not self.ear.open():
            return False
        self._begun = time.perf_counter()
        if self.is_open and not self.voice:  # it was the bar
            self._hand_back()
            self.hide()
            self._open.value = self._open.speed = 0.0
        fresh = not self.is_open
        self.is_open = self.voice = True
        self._wide, self._state = TALK, "off"
        self._read = self.agent.rounds if self.agent.state in ("done", "failed", "off") else -1
        self.orb.gold = came == "mark"
        if fresh and self._open.value == 0:
            self.orb.cloud.value = 0.0
        self.orb.cloud.target = 1.0
        free = (QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()).availableGeometry()
        self._home = QPoint(free.center().x() - self.width() // 2, free.bottom() - self.height() + SHADE - 22)
        self.found.put([])
        self.input.clear()
        self.input.setReadOnly(True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._pass_through(True)
        self._open.target = 1.0
        self._clock, self._still = time.perf_counter(), not look.animations_on()
        self._start_glass()
        self._lay()
        self.show()
        self.raise_()
        self.refresh()
        self._timer.start(16)
        self.repaint()
        self.opened_in, self._begun = 1000 * (time.perf_counter() - self._begun), 0.0
        logging.getLogger("luk").info("focus: listens after %.0f ms", self.opened_in)
        return True

    def open(self, came: str = "luk", note: str = "") -> None:
        """The bar to type into. came says whose icon turns into the cloud: "luk" or "mark"."""
        self._begun = time.perf_counter()
        if self.voice:
            self.voice = self.is_open = False
            self.ear.close()
            self.hide()
            self._open.value = self._open.speed = 0.0
        self._wide = WIDE
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        if self._later_state():
            self._come_forward()
            return
        if not self.is_open:
            self.is_open, self._before = True, front()
            self.agent.finder.refresh(self.agent.tools)
            self.orb.gold = came == "mark"
            if self._open.value == 0:
                self.orb.cloud.value = 0.0
            self.orb.cloud.target = 1.0
            free = (QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()).availableGeometry()
            self._home = QPoint(free.center().x() - self.width() // 2, free.top() + round(free.height() * 0.2) - SHADE)
            self.input.clear()
            self._state = "off"
            self.input.setReadOnly(False)  # it may have closed while something still ran
            self.input.setPlaceholderText(note or self.words["f_ask"])
            self.orb.state = "asleep"
            self._pass_through(False)
            self._typed("", quick=True)
        self._come_forward()

    def _later_state(self) -> bool:
        """It works or asks, so the shortcut only brings the keyboard back to it."""
        return self.is_open and self.agent.state in ("loading", "working", "asking")

    def _come_forward(self) -> None:
        self._open.target = 1.0
        self._clock = time.perf_counter()
        self._still = not look.animations_on()
        self._start_glass()
        self._lay()
        self.show()
        self.raise_()
        self.activateWindow()
        typing = take_keyboard(int(self.winId()))
        self.input.setFocus()
        self._timer.start(16)
        self.repaint()  # now, and not with the next round
        if self._begun:
            self.opened_in, self._begun = 1000 * (time.perf_counter() - self._begun), 0.0
            logging.getLogger("luk").info("focus: open after %.0f ms%s", self.opened_in, "" if typing else ", without the keyboard")

    def dismiss(self) -> None:
        if self.is_open:
            self.is_open = False
            self.ear.close()
            self._open.target = 0.0
            self._hand_back()
            self._pass_through(False)
            self.stay.emit(False)
            self.agent.rest()
            self._timer.start(16)

    def _hand_back(self) -> None:
        """The keyboard goes back to where the user was, at once and not after the fade."""
        if self._before and front() == int(self.winId()):
            go_to(self._before)
        self._before = 0

    def toggle(self, came: str = "luk") -> None:
        self.dismiss() if self.is_open and self.isActiveWindow() else self.open(came)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.is_open and not self.isActiveWindow():
            QTimer.singleShot(60, self._left)

    def _left(self) -> None:
        """The user works somewhere else. What still runs stays in sight, and everything else goes."""
        if self.is_open and not self.isActiveWindow() and self.agent.state not in ("loading", "working", "asking") and time.monotonic() > self._until:
            self.dismiss()

    def closeEvent(self, event) -> None:
        event.ignore()
        self.dismiss()

    # Typing

    def eventFilter(self, _input, event) -> bool:
        if event.type() != QEvent.Type.KeyPress:
            return False
        key = event.key()
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self.found.move_by(1 if key == Qt.Key.Key_Down else -1)
        elif key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.found.move_by(1 if key == Qt.Key.Key_Tab else -1)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.act(as_request=bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier))
        elif key == Qt.Key.Key_Escape:
            self.escape()
        else:
            return False
        return True

    def escape(self) -> None:
        if self.agent.state in ("loading", "working"):
            self.agent.stop()
            if not self.voice:
                self.dismiss()
        elif self.agent.state == "asking" and self._state == "asking":
            self.agent.answer(False)
        elif self.input.text():
            self.input.clear()
            self._typed("")
        else:
            self.dismiss()

    def _typed(self, text: str, quick: bool = False) -> None:
        if self._state in ("done", "failed"):
            self._state = "off"
        self.found.put(self.agent.suggest(text))
        self._soon.start() if len(text.strip()) > 2 else self._soon.stop()
        if len(text.split()) > 2 and self.found.items[0].kind != "do":
            self.agent.warm()  # it looks like a sentence
        self._aim()
        if not quick:
            self._timer.start(16)

    def _look_for_files(self) -> None:
        text = self.input.text()
        threading.Thread(target=lambda: self.found_files.emit(text, self.agent.files(text)), name="focus files", daemon=True).start()

    def _add_files(self, text: str, files: list[Item]) -> None:
        if not files or text != self.input.text() or self._state != "off":
            return
        chosen, items = self.found.at, self.found.items
        last = items[-1:] if items and items[-1].kind == "do" else []
        first = items[: len(items) - len(last)][: MOST - len(last) - min(len(files), 3 if len(items) < 4 else 2)]
        self.found.items = [*first, *files[: MOST - len(first) - len(last)], *last]
        self.found.at = min(chosen, len(self.found.items) - 1) if items and chosen < len(first) else 0
        self.found.update()
        self._aim()

    def act(self, as_request: bool = False) -> None:
        """Enter: do what is chosen."""
        state = self.agent.state
        if state == "asking":
            if time.monotonic() - self._asked_at > 0.4:  # an Enter that was meant for the line before is no yes
                self.agent.answer(True)
            return
        if state in ("loading", "working") and self._state == state:
            return
        text = self.input.text().strip()
        item = Item("do", text, "", text) if as_request and text else self.found.items[self.found.at] if self.found.items else None
        if not item:
            return
        if item.kind == "place":
            self.agent.finder.used(item)
            self._shell.leave_focus(item.what)
            return
        if item.kind == "window":
            self.agent.run(item)
            self.dismiss()
            return
        self.agent.run(item)
        if item.kind in ("app", "file", "folder", "link"):
            self._until = 0.0
        self.refresh()

    # What the agent says

    def refresh(self) -> None:
        agent, before = self.agent, self._state
        if self.ear.on and not self.voice:
            self.listen()  # the user has called it by its name
            return
        if self.voice:
            self._refresh_voice()
            return
        if not self.is_open and agent.state != "asking":
            return
        self._state = state = agent.state
        busy = state in ("loading", "working")
        if busy and before not in ("loading", "working"):
            self.input.clear()
            self._hand_back()  # it works in the window that the user came from
            self.stay.emit(True)
        if not busy and before in ("loading", "working"):
            self.stay.emit(False)
        self.input.setReadOnly(busy or state == "asking")
        self.input.setPlaceholderText((self.words["f_loading"] if state == "loading" else agent.line or self.words["f_working"]) if busy else self.words["f_ask"])
        self.orb.state = {"loading": "thinking", "working": "thinking", "asking": "listening"}.get(state, "asleep")
        self._pass_through(busy)
        if state == "asking" and before != "asking":
            self._asked_at = time.monotonic()
            if not self.is_open:
                self.is_open = True
                self._come_forward()
        if state in ("done", "failed"):
            self._until = time.monotonic() + SHOWN
            if state == "done" and agent.brief or not agent.line:
                self.dismiss()
                return
        self.reply.setText(agent.question if state == "asking" else agent.line if state in ("done", "failed") else "")
        self._aim()
        self._timer.start(16)

    def _refresh_voice(self) -> None:
        """What it hears, does, asks or has found out, in one line or a few."""
        agent, ear, before, w = self.agent, self.ear, self._state, self.words
        busy = agent.state in ("loading", "working")
        state = agent.state if agent.state in ("loading", "working", "asking", "failed") or agent.state == "done" and agent.line and not agent.brief else "off"
        if state in ("done", "failed") and ear.state == "hearing":
            self._read = agent.rounds  # the user is speaking again
        if state in ("done", "failed") and self._read == agent.rounds:
            state = "off"
        if not ear.on and not busy and state == "off" and not ear.note:
            self.dismiss()
            return
        self._state = state
        if busy != (before in ("loading", "working")):
            self.stay.emit(busy)
        if state in ("done", "failed") and before != state or ear.note:
            self._until = time.monotonic() + max(SHOWN, 0.06 * len(ear.note or agent.line))
        if state == "asking" and before != "asking":
            self._asked_at = time.monotonic()
        hears = ear.state == "hearing"
        if busy and not hears:
            line = w["f_loading"] if state == "loading" else agent.line or w["f_working"]
        else:
            line = ear.heard if ear.state == "writing" else w["f_hears" if hears else "f_listens"] if ear.on else agent.line
        self.input.setPlaceholderText(line)
        self.way_out.setText(w["f_stop"] if busy else w["f_let_go"] if ear.held else w["f_close"].format(self._shell.keys))
        self.orb.state = "hearing" if hears else "thinking" if busy or ear.state == "writing" else "listening"
        self.reply.setText(agent.question if state == "asking" else ear.note or (agent.line if state in ("done", "failed") else ""))
        self._pass_through(state != "asking")  # its two buttons can be pressed
        self._aim()
        self._timer.start(16)

    def _pass_through(self, on: bool) -> None:
        """While Focus works in other windows its own must not catch the mouse."""
        if on == self._through:
            return
        self._through = on
        user, handle = ctypes.windll.user32, wintypes.HWND(int(self.winId()))
        style = user.GetWindowLongW(handle, -20)
        user.SetWindowLongW(handle, -20, style | 0x20 if on else style & ~0x20)

    # Size and movement

    def _aim(self) -> None:
        self._folded = self._state in ("loading", "working")
        talks = (self._state in ("asking", "done", "failed") or self.voice) and bool(self.reply.text())
        if talks:
            tall = min(REPLY, self.reply.heightForWidth(self._wide - 44)) + 24 + (42 if self._state == "asking" else 0)
        else:
            tall = 0 if self._folded or not self.found.items else len(self.found.items) * LINE + 2 * EDGE - 4
        self._tall.target = float(tall)
        self.found.setVisible(not talks and not self._folded)
        self.reply.setVisible(talks)
        self.choice.setVisible(talks and self._state == "asking")
        self.way_out.setVisible(self._folded or self.voice)
        if self._still or self._open.value == 0:
            self._tall.value, self._tall.speed = self._tall.target, 0.0

    def _lay(self) -> None:
        shown = min(1.0, max(0.0, self._open.value))
        tall = round(self._tall.value)
        wide = self._wide
        self._body.setGeometry((self.width() - wide) // 2, self.height() - SHADE - ROW - tall if self.voice else SHADE, wide, ROW + tall)  # at the bottom it grows upwards
        self._row.setGeometry(0, 0, wide, ROW)
        self.found.setGeometry(0, ROW, WIDE, MOST * LINE + 2 * EDGE)
        words_tall = min(REPLY, self.reply.heightForWidth(self._wide - 44))
        self.reply.setGeometry(22, ROW + 4, wide - 44, words_tall)
        self.choice.setGeometry(22, ROW + words_tall + 14, wide - 44, 32)
        spot = QPoint(self._home.x(), self._home.y() - (0 if self._still else round((1 - shown) * (-10 if self.voice else 10))))
        if spot != self.pos():
            self.move(spot)
        self.setWindowOpacity(shown)
        if self._backdrop:
            box, ratio = wintypes.RECT(), self.devicePixelRatioF()
            ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(int(self.winId())), ctypes.byref(box))
            glass: QRect = self._body.geometry()
            self._spot = (box.left + round(glass.x() * ratio), box.top + round(glass.y() * ratio), round(glass.width() * ratio), round(glass.height() * ratio))
            self._backdrop.put(*self._spot)
            self._look_through()
        self.update()

    def _advance(self) -> None:
        now = time.perf_counter()
        dt, self._clock = min(0.05, now - self._clock), now
        moving = False
        for spring in (self._open, self._tall):
            if spring.value != spring.target:
                moving = True
                if self._still and spring is self._tall:
                    spring.value, spring.speed = spring.target, 0.0
                else:
                    spring.step(dt)
        if moving:
            self._lay()
        if self._open.target == 0.0 and self._open.value < 0.02:  # also if it went before it had come
            self._open.value = self._open.speed = 0.0
            self._timer.stop()  # hidden: no more work
            self.hide()
            self.stop_glass()
            self.voice = False
            return
        if self._view and self._clear < 1:
            self._clear = 1.0 if self._still else min(1.0, self._clear + dt / 0.14)
            self.update()
        part = self.agent.loaded
        if self.is_open:
            self.orb.cloud.target = 1.0 if part is None else 0.2 + 0.72 * part
        self.orb.advance(dt, self._shell.service.levels()[0] if self.voice else 0.0, 0.0, self._still)
        if self.voice:
            if self.reply.text() and self._state != "asking" and time.monotonic() > self._until:
                self.ear.note, self._read = "", self.agent.rounds
                self.refresh()
            return
        if self.is_open and self._state in ("done", "failed") and not self.isActiveWindow() and time.monotonic() > self._until and not self.underMouse():
            self.dismiss()

