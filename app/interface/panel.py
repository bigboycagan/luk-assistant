"""LUK on the screen: a small living orb at the top, which opens into a bar of clear glass when the user clicks it.

The orb alone is there also during a conversation, and its movement tells what LUK is doing. The glass comes only with a click on
the orb, with the shortcut or from the tray, and goes back into the orb with another click or when it is no longer used. A right click on the orb closes or opens
the microphone.
"""
import ctypes
import os
import time
from ctypes import wintypes

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.assistant.watch import in_full_screen
from app.interface import look
from app.interface.look import Icon, Ink, MainButton, Spring, font
from app.interface.coworker_page import CoworkerPage
from app.interface.orb import Orb
from app.interface.pane import ROW, SHADE, Pane, take_keyboard
from app.interface.pages import InstructionsPage, MemoryPage, SettingsPage
from app.interface.words import words
from app.memory.store import Store

REST, WIDE = 316, 452  # width of the bar at rest and in use
ANSWER, PAGE = 300, 430  # the most that an answer may open, and what a page opens
RECENT = 120  # seconds in which a reply still shows when the user opens the bar
LINGER = 6  # seconds that the open bar waits after a conversation
GAP = 8  # what stays free around the glass when Mark's page fills the screen
DRAG = 5  # pixels that make a click a drag


def style(ink: Ink) -> str:
    return f"""
QLabel {{ color: {ink.text}; background: transparent; }}
QLabel[tone="muted"] {{ color: {ink.muted}; }}
QLabel[tone="fault"] {{ color: {ink.fault}; }}
#row {{ border-bottom: 1px solid {ink.css(30)}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {ink.css(70)}; border-radius: 3px; min-height: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QLineEdit {{ color: {ink.text}; background: {ink.css(22)}; border: 1px solid transparent; border-radius: 15px; padding: 0 12px; min-height: 28px; selection-background-color: #2F6FD6; selection-color: #FFFFFF; }}
QLineEdit:focus {{ border-color: {ink.css(120)}; }}
QPlainTextEdit {{ color: {ink.text}; background: {ink.css(22)}; border: 1px solid transparent; border-radius: 15px; padding: 5px 12px; selection-background-color: #2F6FD6; selection-color: #FFFFFF; }}
QPlainTextEdit:focus {{ border-color: {ink.css(120)}; }}
QPushButton {{ color: {ink.text}; background: {ink.css(30)}; border: 1px solid transparent; border-radius: 15px; padding: 0 16px; min-height: 28px; }}
QPushButton:hover {{ background: {ink.css(48)}; }}
QPushButton:focus {{ border-color: {ink.css(140)}; }}
QPushButton:pressed {{ background: {ink.css(66)}; }}
QPushButton[main="true"] {{ color: #FFFFFF; background: #2466E0; }}
QPushButton[main="true"]:hover {{ background: #2F74EE; }}
QPushButton[main="true"]:pressed {{ background: #1C54BE; }}
QPushButton:disabled, QPushButton[main="true"]:disabled {{ color: {ink.css(110)}; background: {ink.css(18)}; }}
#sure {{ color: {ink.text}; background: transparent; spacing: 9px; }}
#sure::indicator {{ width: 16px; height: 16px; border: 1px solid {ink.css(150)}; border-radius: 5px; background: {ink.css(16)}; }}
#sure::indicator:checked {{ width: 10px; height: 10px; background: #2466E0; border: 4px solid {ink.text}; }}
#sure:focus {{ text-decoration: underline; }}
#bubble {{ background: {ink.css(38)}; border-radius: 17px; padding: 8px 14px; }}
#code, #command {{ background: rgba(0, 0, 0, {96 if ink is look.WHITE else 18}); border-radius: 12px; }}
#command {{ padding: 9px 12px; }}
#card {{ background: {ink.css(24)}; border: 1px solid {ink.css(26)}; border-radius: 18px; }}
#composer {{ background: {ink.css(26)}; border: 1px solid {ink.css(22)}; border-radius: 21px; }}
#ask, #ask:focus {{ background: transparent; border: none; padding: 0; }}
#feed QScrollBar:vertical {{ width: 4px; }}
#feed QScrollBar::handle:vertical {{ background: {ink.css(46)}; border-radius: 2px; }}
#feed QScrollBar::handle:vertical:hover {{ background: {ink.css(110)}; }}
QToolTip {{ color: {look.TEXT}; background: {look.GROUND}; border: 1px solid {look.EDGE}; padding: 4px 8px; }}
"""


_FIELD = "QLineEdit, QLineEdit:focus {{ background: transparent; border: none; padding: 0; placeholder-text-color: {}; }}"


class Answer(QScrollArea):
    """What opens below the bar: a note about LUK's condition, the reply, and the question that waits for a yes."""

    def __init__(self, shell, w: dict[str, str]):
        super().__init__(widgetResizable=True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.note, self.reply = self._line(9.5), self._line(11.5)
        self.reply.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.choice = QWidget()
        buttons = QHBoxLayout(self.choice)
        buttons.setContentsMargins(0, 6, 0, 2)
        buttons.setSpacing(8)
        for label, yes in ((w["yes"], True), (w["no"], False)):
            button = QPushButton(label)
            button.setFont(font(10.5, 600))
            button.setProperty("main", yes)
            button.clicked.connect(lambda _=False, y=yes: shell.service.answer(y))
            buttons.addWidget(button)
        buttons.addStretch()
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(20, 2, 18, 18)
        column.setSpacing(8)
        for widget in (self.reply, self.choice, self.note):
            column.addWidget(widget)
        column.addStretch()
        self.setWidget(content)

    @staticmethod
    def _line(size: float) -> QLabel:
        label = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        label.setFont(font(size))
        return label

    def fill(self, reply: str, asking: bool, note: str, fault: bool) -> None:
        if reply != self.reply.text():
            self.verticalScrollBar().setValue(0)
        self.reply.setText(reply)
        self.reply.setVisible(bool(reply))
        self.choice.setVisible(asking)
        self.note.setText(note)
        self.note.setVisible(bool(note))
        tone = "fault" if fault else "muted"
        if tone != self.note.property("tone"):
            self.note.setProperty("tone", tone)
            self.note.style().polish(self.note)

    def wanted(self) -> int:
        """The height that shows everything, up to a limit. 0 when there is nothing."""
        parts = [w for w in (self.reply, self.choice, self.note) if not w.isHidden()]
        inside = WIDE - 38
        heights = [w.heightForWidth(inside) if w is not self.choice else w.sizeHint().height() for w in parts]
        return min(ANSWER, sum(heights) + 8 * (len(parts) - 1) + 20) if parts else 0


class Panel(Pane):
    def __init__(self, shell):
        super().__init__(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
        self._shell, self._w = shell, words("en")
        self.page, self.is_open = "talk", False
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # a voice must not take the keyboard away from the user's work
        self.setWindowTitle("LUK")
        look.ink = look.WHITE
        self.setStyleSheet(style(look.ink))
        self._full, self._small = QSize(WIDE + 2 * SHADE, ROW + PAGE + 2 * SHADE), QSize(ROW + 2 * SHADE, ROW + 2 * SHADE)
        self.resize(self._full)  # the window stays as it is while the glass in it grows. Around the orb alone a small one is enough
        self._place = Store("panel", {})
        self._home, self._grab, self._moved = QPoint(), None, False  # home is the middle of the bar's upper edge
        self._over, self._fresh = False, True
        self._open, self._wide, self._tall = Spring(0.0, 0.30), Spring(ROW, 0.38), Spring(0.0, 0.38)
        self.large, self._grown = False, Spring(0.0, 0.38)  # Mark's page can fill the screen
        self._clock, self._still = 0.0, not look.animations_on()
        self._quiet_at = 0.0  # when the conversation ended
        self._second_look = QTimer(self, interval=700)
        self._second_look.timeout.connect(self._look_around)

        w = self._w
        self._body = QWidget(self)  # the glass. It clips everything while it grows
        self._talk, self._head = QWidget(self._body), QWidget(self._body)
        self.orb = Orb(44)
        self.input = QLineEdit()
        self.input.setFont(font(11.5))
        self.input.returnPressed.connect(self._send)
        self.input.textChanged.connect(self._aim)
        self.settings = self._icon(look.SETTINGS, w["settings"], lambda: self.show_page("settings"))
        self.hide_button = self._icon(look.CLOSE, w["hide"], self.dismiss, 9)
        self.button = MainButton()
        self.button.clicked.connect(lambda: shell.service.interrupt() if self.button.kind == "stop" else self._toggle_mic())
        self._across(self._talk, (4, 10), self.orb, self.input, self.settings, self.button, self.hide_button)
        self._talk.layout().setStretch(1, 1)
        self.title = QLabel("")
        self.title.setFont(font(12.5, 600))
        self.memory = self._icon(look.MEMORY, w["memory"], lambda: self.show_page("memory"))
        self.rules = self._icon(look.RULES, w["rules"], lambda: self.show_page("rules"))
        self.coworker = self._icon(look.COWORKER, w["coworker"], lambda: self.show_page("coworker"))
        self.to_focus = self._icon(look.CLOUD, "Focus", lambda: shell.open_focus())
        self._across(self._head, (9, 9), self._icon(look.BACK, w["back"], self._back), self.title, self.to_focus, self.coworker, self.rules, self.memory, self._icon(look.CLOSE, w["hide"], self.dismiss, 9))
        self._head.layout().setStretch(1, 1)
        self.answer = Answer(shell, w)
        self.answer.setParent(self._body)
        self._second: QWidget | None = None

        QShortcut(QKeySequence("Escape"), self, self._escape)
        QShortcut(QKeySequence("Ctrl+M"), self, self._toggle_mic)
        QShortcut(QKeySequence("F11"), self, self.enlarge)
        self._timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._advance)
        self.refresh()
        self._lay()

    @staticmethod
    def _icon(glyph: str, name: str, act, points: float = 11) -> Icon:
        icon = Icon(glyph, name, 32, points)
        icon.clicked.connect(lambda: act())
        return icon

    @staticmethod
    def _across(row: QWidget, sides: tuple[int, int], *widgets: QWidget) -> None:
        line = QHBoxLayout(row)
        line.setContentsMargins(sides[0], 0, sides[1], 0)
        line.setSpacing(4)
        for widget in widgets:
            line.addWidget(widget)

    # What the glass asks

    def _there(self, body: QRectF) -> float:
        return min(1.0, (body.width() - ROW) / 90)  # it forms while the bar widens, and beside the orb alone there is none

    def _thick(self) -> float:
        return self._grown.value

    def _most(self) -> tuple[int, int]:
        return WIDE, ROW + PAGE

    def _inked(self, ink: Ink) -> None:
        if not self.large:
            self.write_in(ink)

    # Showing and hiding

    def rest(self) -> None:
        """Show the orb alone."""
        if not self.isVisible():
            self._still = not look.animations_on()
            self._home = self._resting_place()
            self._wide.value, self._tall.value = float(ROW), 0.0
            self._clock = time.perf_counter()
            self._timer.start(16)
        self._open.target = 1.0
        self._second_look.start()
        self.refresh()
        self._lay()
        self.show()
        self.raise_()

    def open(self, page: str = "talk") -> None:
        """Widen into the bar."""
        if not self.is_open:
            self._fresh = time.monotonic() - getattr(self._shell, "told", 0.0) < RECENT
            self.is_open, self._quiet_at = True, time.monotonic()
            self._start_glass()
        if page == "talk" and self._shell.service.desk and self._shell.service.desk.on:
            page = "coworker"  # what the user writes now is for the large model
        self.show_page(page)
        self.rest()
        self.activateWindow()
        take_keyboard(int(self.winId()))

    def arrive(self, page: str) -> None:
        """The user comes from Focus: its cloud becomes the icon here."""
        self.orb.cloud.value, self.orb.cloud.target = 1.0, 0.0
        self.open(page)
        if page != self.page:  # Mark is there, but the user asked for LUK
            self.show_page(page)
        if page == "coworker" and isinstance(self._second, CoworkerPage):
            self._second.from_focus()

    def dismiss(self) -> None:
        """Draw back into the orb, the way it came."""
        self.enlarge(False)
        self.is_open = False
        self._aim()

    def vanish(self, for_good: bool = True) -> None:
        """Go completely: LUK ends, or something fills the screen for a while."""
        if for_good:
            self._second_look.stop()
        self.enlarge(False)
        self.is_open, self._open.target = False, 0.0
        self._aim()

    def enlarge(self, on: bool | None = None) -> None:
        """Let Mark's page fill the screen, or bring it back. As large as that the glass is a calm dark sheet: it is easier to
        read on, and nothing behind it has to be softened."""
        on = not self.large if on is None else on
        if on == self.large or on and (self.page != "coworker" or not self.is_open):
            return
        self.large, self._grown.target = on, float(on)
        if on:
            self.write_in(look.WHITE)
        else:
            self._start_glass()
        if isinstance(self._second, CoworkerPage):
            self._second.tell_size(on)
            self._second.growing(True)
        self._timer.setInterval(16)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.large and not self.isActiveWindow():
            QTimer.singleShot(120, self._step_aside)

    def _step_aside(self) -> None:
        """Another program has come to the front, so the page must not cover it."""
        owner = wintypes.DWORD()
        user32 = ctypes.windll.user32
        user32.GetWindowThreadProcessId(ctypes.c_void_p(user32.GetForegroundWindow()), ctypes.byref(owner))
        if owner.value not in (0, os.getpid()):
            self.enlarge(False)

    def _look_around(self) -> None:
        """Make room for a game or a film, and fold the bar when nobody needs it any more."""
        if not self.is_open:
            full = in_full_screen()
            if full and self._open.target:
                self.vanish(for_good=False)
            elif not full and not self._open.target:
                self.rest()
            return
        shell, now = self._shell, time.monotonic()
        busy = shell.state in ("listening", "hearing", "thinking", "speaking") and shell.service.listening
        if busy or shell.question or shell.problem or self._over or self.isActiveWindow() or self.page != "talk" or self.input.text():
            self._quiet_at = now
        elif now - self._quiet_at > LINGER:
            self.dismiss()

    def closeEvent(self, event) -> None:
        event.ignore()  # Alt+F4 only folds it, like the cross
        self.dismiss()

    def _resting_place(self) -> QPoint:
        if saved := self._place.value.get("bar"):
            spot = QPoint(*saved)
            if any(s.availableGeometry().contains(self._bar_at(spot)) for s in QApplication.screens()):
                return spot
        free = (QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()).availableGeometry()
        return QPoint(free.center().x(), free.top() + 8)

    @staticmethod
    def _bar_at(spot: QPoint) -> QRect:
        return QRect(spot.x() - ROW // 2, spot.y(), ROW, ROW)

    # Size and movement

    def _aim(self, *_ignored) -> None:
        """Decide how large the glass should be now."""
        tall = 0 if not self.is_open else PAGE if self.page != "talk" else self.answer.wanted()
        used = tall or self._over or self.input.text() or self.button.kind == "stop"
        self._tall.target = float(tall)
        self._wide.target = float(ROW if not self.is_open else WIDE if used else REST)
        self._timer.setInterval(16)

    def _lay(self) -> None:
        """Put everything where the springs are."""
        shown = min(1.0, max(0.0, self._open.value))
        wide, tall = round(self._wide.value), round(self._tall.value)
        size = self._full if self.is_open or wide != ROW or tall else self._small
        body = QRect((size.width() - wide) // 2, SHADE, wide, ROW + tall)
        grown = min(1.0, max(0.0, self._grown.value))
        if grown or self.large:
            body = self._fill_screen(size, body, tall, grown)
        else:
            self._place_window(size, shown, tall)
        self._body.setGeometry(body)
        wide = body.width()
        talk = self.page == "talk"
        self._talk.setVisible(talk)
        self._head.setVisible(not talk and self.page != "coworker")  # Mark's page has a head of its own
        for row in (self._talk, self._head):
            row.setGeometry(0, 0, max(wide, 200), ROW)
        for icon in (self.settings, self.hide_button):
            icon.appear(round(min(1.0, max(0.0, (wide - REST) / (WIDE - REST - 4))), 2))
        self.answer.setVisible(talk and tall > 0)
        # Laid out at full width from the start, so that no line breaks while the glass grows
        self.answer.setGeometry((wide - WIDE) // 2, ROW, WIDE, max(tall, int(self._tall.target)))
        if self._second:
            own = isinstance(self._second, CoworkerPage)
            broad = max(WIDE, wide) if own else WIDE
            self._second.setGeometry((wide - broad) // 2, 0 if own else ROW, broad, max(PAGE + ROW, body.height()) if own else PAGE - 10)
        self.setWindowOpacity(shown)
        if self._backdrop and not grown and not self.large:
            box, ratio = wintypes.RECT(), self.devicePixelRatioF()
            ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(int(self.winId())), ctypes.byref(box))
            glass = self._body.geometry()
            self._spot = (box.left + round(glass.x() * ratio), box.top + round(glass.y() * ratio), round(glass.width() * ratio), round(glass.height() * ratio))
            self._backdrop.put(*self._spot)
            self._look_through()
        self.repaint() if self._moved else self.update()  # in the user's hand the glass shows its new place at once

    def _fill_screen(self, size: QSize, body: QRect, tall: int, grown: float) -> QRect:
        """The window takes the whole free screen at once, and the glass in it grows from where it was."""
        free, lift = self._room(tall)
        small = body.translated(self._home.x() - size.width() // 2, self._home.y() - SHADE + lift)
        most, window = free.adjusted(GAP, GAP, -GAP, -GAP), free.adjusted(-SHADE, -SHADE, SHADE, SHADE)
        if window != self.geometry():
            self.setGeometry(window)
        edges = [round(a + (b - a) * grown) for a, b in zip(small.getCoords(), most.getCoords())]
        return QRect(QPoint(*edges[:2]), QPoint(*edges[2:])).translated(-window.topLeft())

    def _room(self, tall: int) -> tuple[QRect, int]:
        """The free part of the screen, and how far the bar has to go up in it to fit."""
        free = (QApplication.screenAt(self._home) or QApplication.primaryScreen()).availableGeometry()
        return free, min(0, free.bottom() - 8 - (self._home.y() + ROW + tall)) if self.is_open or tall else 0

    def _place_window(self, size: QSize, shown: float, tall: int) -> None:
        _, lift = self._room(tall)  # near the lower edge it grows upwards instead
        spot = QRect(QPoint(self._home.x() - size.width() // 2, self._home.y() - SHADE + lift - (0 if self._still else round((1 - shown) * 14))), size)
        if spot != self.geometry():
            if self._moved and self._spot:  # the new view is made before the window moves, so that both arrive together
                ratio, step = self.devicePixelRatioF(), spot.topLeft() - self.geometry().topLeft()
                self._spot = (self._spot[0] + round(step.x() * ratio), self._spot[1] + round(step.y() * ratio), *self._spot[2:])
                self._look_through()
            self.setGeometry(spot)

    def _advance(self) -> None:
        now = time.perf_counter()
        dt, self._clock = min(0.05, now - self._clock), now
        springs, moving = (self._open, self._wide, self._tall, self._grown), False
        for spring in springs:
            if spring.value != spring.target:
                moving = True
                if self._still and spring is not self._open:  # without movement it only fades
                    spring.value, spring.speed = spring.target, 0.0
                else:
                    spring.step(dt)
        if moving:
            self._lay()
            if self._grown.value == self._grown.target:
                if self.large:
                    self.stop_glass()
                if isinstance(self._second, CoworkerPage):
                    self._second.growing(False)
            if self._open.value == self._open.target == 0.0:
                self._timer.stop()  # hidden: no more work
                self.hide()
                self.stop_glass()
                return
        if self._backdrop and not self.is_open and not self._over and self._wide.value == ROW:
            self.stop_glass()  # nothing to see through beside the orb alone
        if self._view and self._clear < 1:
            self._clear, moving = 1.0 if self._still else min(1.0, self._clear + dt / 0.16), True
            self.update()
        if self.orb.cloud.value and (focus := self._shell.service.focus):  # the user comes from Focus, whose cloud gathers into LUK
            self.orb.cloud.target = 0.0 if (part := focus.returning) is None else 0.75 * (1 - part)
        self.orb.advance(dt, *self._shell.service.levels(), self._still)
        pace = 16 if self.orb.state != "off" and not self._still or moving else 50
        if self._timer.interval() != pace:
            self._timer.setInterval(pace)

    # The view through the glass

    def _start_glass(self) -> None:
        if not self.large:
            super()._start_glass()

    def write_in(self, ink: Ink) -> None:
        if ink is not look.ink:
            look.ink = ink
            self.setStyleSheet(style(ink))
            self.refresh()

    # What it shows

    def refresh(self, kind: str = "") -> None:
        shell, service, w = self._shell, self._shell.service, self._w
        if kind == "coworker":
            if isinstance(self._second, CoworkerPage):
                self._second.renew()
            return
        if kind in ("user", "luk", "confirm", "error"):
            self._fresh = True
        loading, state, note = service.loading, shell.state, ""
        if state in ("asleep", "listening", "hearing", "loading"):
            if not service.listening:
                state = "off"
            elif service.mic_problem:
                state, note = "off", service.mic_problem
            elif "ears" in loading:
                state = "loading"
        if shell.problem:
            state, note = "error", shell.problem
        elif loading:
            note = w["still"].format(", ".join(w["hearing_part" if p == "hearing" else p] for p in loading))
        elif not note and shell.notice:
            note = w[shell.notice]
        working = state in ("thinking", "speaking")
        # The bar says what LUK heard while it works on it, and otherwise what LUK is doing
        line = shell.user if working and shell.user else w["no_mic"] if service.mic_problem and state == "off" else w[state]
        room = WIDE - 44 - 34 - 2 * 32 - 48
        self.input.setPlaceholderText(self.input.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, room))
        self.input.setAccessibleName(w["type"])
        self.input.setStyleSheet(_FIELD.format(look.ink.text if working or state in ("listening", "hearing") else look.ink.muted))
        self.orb.state = "loading" if loading and state == "asleep" else state
        self.orb.loaded = 1 - len(loading) / 4
        reply = shell.question if shell.question and not shell.reply else shell.reply
        self.answer.fill((reply or "") if self._fresh or shell.question else "", bool(shell.question), note, state == "error")
        on = service.listening
        self.button.show_as("stop" if working else "mic" if on else "off", w["stop" if working else "mute" if on else "unmute"])
        self.orb.setToolTip(w["right_mute" if on else "right_unmute"])
        self._aim()

    def show_page(self, page: str) -> None:
        if page != self.page or (page != "talk" and not self._second):
            if self._second:
                self._second.deleteLater()
                self._second = None
            if page != "talk":
                self._second = {"memory": MemoryPage, "settings": SettingsPage, "coworker": CoworkerPage, "rules": InstructionsPage}[page](self._shell, self._w)
                if page == "coworker":
                    self._second.left.connect(self._back)
                    self._second.closed.connect(self.dismiss)
                    self._second.resized.connect(self.enlarge)
                self._second.setParent(self._body)
                self._second.show()
        if page != "coworker":
            self.enlarge(False)
        self.page = page
        self.title.setText("" if page == "talk" else self._w[page])
        self.memory.setVisible(page != "memory")
        self.rules.setVisible(page != "rules")
        self.coworker.setVisible(page != "coworker")
        self._aim()
        self._lay()
        (self.input if page == "talk" else self._second).setFocus()

    # What the user does

    def _send(self) -> None:
        text = self.input.text().strip()
        if text and "ears" not in self._shell.service.loading:
            self.input.clear()
            self._shell.service.type(text)

    def _toggle_mic(self) -> None:
        self._shell.set_listening(not self._shell.service.listening)

    def _back(self) -> None:
        self.show_page("talk")

    def _escape(self) -> None:
        if self.page == "coworker" and isinstance(self._second, CoworkerPage) and self._second.escape():
            return
        if self._shell.state in ("speaking", "thinking"):
            self._shell.service.interrupt()
        elif self.large:
            self.enlarge(False)
        elif self.page != "talk":
            self._back()
        else:
            self.dismiss()

    def enterEvent(self, _event) -> None:
        self._over = True
        self._start_glass()  # over the orb alone it is made ready, so that a click finds it there
        self._lay()
        self._aim()

    def leaveEvent(self, _event) -> None:
        self._over = False
        self._aim()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.large:
            self._grab, self._moved = event.globalPosition().toPoint() - self._home, False
            self.orb.pressed = self._on_orb(event)
            if self._backdrop:
                self._backdrop.move(True)  # from now on the whole screen is at hand, wherever the glass goes

    def mouseMoveEvent(self, event) -> None:
        if self._grab is not None:
            to = event.globalPosition().toPoint() - self._grab
            if self._moved or (to - self._home).manhattanLength() > DRAG:
                self._home, self._moved, self.orb.pressed = to, True, False
                self._lay()

    def contextMenuEvent(self, event) -> None:
        if self.orb.isVisible() and QRect(self.orb.mapTo(self, QPoint()), self.orb.size()).contains(event.pos()):
            self._toggle_mic()

    def _on_orb(self, event) -> bool:
        return QRect(self.orb.mapTo(self, QPoint()), self.orb.size()).contains(event.position().toPoint())

    def mouseReleaseEvent(self, event) -> None:
        pressed, self.orb.pressed, self._grab = self.orb.pressed, False, None
        if self._backdrop:
            self._backdrop.move(False)
        if pressed and self._on_orb(event):
            self.dismiss() if self.is_open else self.open()
        if self._moved:
            self._moved = False
            free = (QApplication.screenAt(self._home) or QApplication.primaryScreen()).availableGeometry()
            self._home = QPoint(min(max(self._home.x(), free.left() + WIDE // 2), free.right() - WIDE // 2),
                                min(max(self._home.y(), free.top()), free.bottom() - ROW))
            self._place.set({"bar": [self._home.x(), self._home.y()]})
            self._lay()

