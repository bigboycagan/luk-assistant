"""Where the user talks with Mark, the large model.

The conversation leads. The user's words stand in bubbles, Mark's stand plainly on the glass, what it does folds into one
quiet line, and code has panels of its own. Everything about the project hangs on its name in the upper left.
"""
import math
import re
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QLinearGradient, QPainter, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import QCheckBox, QFileDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app.coworker.commands import ALL
from app.interface import look
from app.interface.attached import Activity, Changes, Tray
from app.interface.look import Icon, Switch, font
from app.interface.orb import Orb
from app.interface.parts import (ADD, CHEVRON, FOLDER, LOCK, MORE, OPEN_LOCK, STOP, Ask, Bubble, Choice, Message, PlanBar, Popover, Pressable, SendButton, Steps, glyphs, gold,
                                 mono, say, sheet_colours)

_SHOWN = 80  # lines
LARGER, SMALLER = "\ue740", "\ue73f"
_COLUMN = 760  # the widest that a line of the conversation gets in a large window
_SILENT = ("mark_done", "ask_user", "propose_plan")  # the plan and the question themselves show these


class Name(Pressable):
    """The project, and below it what Mark is doing. A press opens the list of projects."""

    def __init__(self):
        super().__init__()
        self.name, self.status = "", ""
        self.setFixedHeight(44)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(200, 44)

    def tell(self, name: str, status: str) -> None:
        if (name, status) != (self.name, self.status):
            self.name, self.status = name, status
            self.setAccessibleName(f"{name}. {status}")
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(font(12, 600, True))
        write = painter.fontMetrics()
        room = self.width() - (24 if self.isEnabled() else 4)
        name = write.elidedText(self.name, Qt.TextElideMode.ElideRight, room - 8)
        if self.isEnabled() and (self.underMouse() or self.isDown() or self.hasFocus()):
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(look.ink.thin(40 if self.isDown() else 22))
            painter.drawRoundedRect(QRectF(0, 1, write.horizontalAdvance(name) + 30, 23), 8, 8)
        painter.setPen(QColor(look.ink.text))
        painter.drawText(QRectF(6, 0, room, 24), Qt.AlignmentFlag.AlignVCenter, name)
        if self.isEnabled():
            painter.setFont(glyphs(7))
            painter.drawText(QRectF(6 + write.horizontalAdvance(name) + 5, 1, 14, 24), Qt.AlignmentFlag.AlignCenter, CHEVRON)
        painter.setFont(font(9.5))
        painter.setPen(QColor(look.ink.muted))
        painter.drawText(QRectF(6, 24, self.width() - 8, 18), Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(self.status, Qt.TextElideMode.ElideRight, self.width() - 8))


class Lock(Icon):
    """Closed: Mark asks. Open and golden: Mark has full access."""

    def paintEvent(self, event) -> None:
        if self.glyph == OPEN_LOCK:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            fill = gold()
            fill.setAlpha(56)
            painter.setBrush(fill)
            painter.drawEllipse(self.rect())
            painter.end()
        super().paintEvent(event)


class Plus(Pressable):
    """The button for Full+ access. Quiet while it is off, and red for as long as it is on."""

    def __init__(self, name: str):
        super().__init__(name)
        self.on = False
        self.setFont(font(9.5, 600))
        self.setFixedSize(54, 26)

    def tell(self, on: bool, name: str) -> None:
        self.on = on
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lit = self.isDown() or self.underMouse() or self.hasFocus()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#D9372B" if lit else "#C42B1F") if self.on else look.ink.thin(44 if lit else 22))
        painter.drawRoundedRect(QRectF(self.rect()), 13, 13)
        painter.setPen(QColor("#FFFFFF" if self.on else look.ink.text if lit else look.ink.muted))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Full+")


class Card(QFrame):
    """Something that needs the user, or that is ready for them."""

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(16, 13, 16, 14)
        self.column.setSpacing(7)


class Result(Card):
    def __init__(self, page):
        super().__init__()
        self._page = page
        self.head, self.made, self.use, self.untested = say(size=11.5, weight=600), say(size=11), say(size=10.5), say(size=9.5, tone="muted")
        self.open, self.show_in = page.button("", lambda: page.desk.open_result(), True), page.button(page.w["cw_show"], lambda: page.desk.show_folder())
        self.changes = page.button(page.w["cw_changes"], lambda: page.show_changes(True))
        for widget in (self.head, self.made, self.use, self.untested):
            self.column.addWidget(widget)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.setContentsMargins(0, 5, 0, 0)
        row.addWidget(self.open)
        row.addWidget(self.show_in)
        row.addWidget(self.changes)
        row.addStretch()
        self.column.addLayout(row)

    def set(self, said: tuple) -> None:
        said, w = dict(said), self._page.w
        self.head.setText(w["cw_ready"])
        self.made.setText(said.get("made", ""))
        self.use.setText(said.get("use", ""))
        self.untested.setText(f"{w['cw_untested']}: {said['untested']}" if said.get("untested") else "")
        for widget in (self.made, self.use, self.untested):
            widget.setVisible(bool(widget.text()))

    def offer(self, result: Path | None) -> None:
        self.open.setVisible(bool(result))
        if result:
            self.open.setText(self._page.w["cw_open"].format(result.name))


class Permission(Card):
    """A question that waits for a yes. A command stands in a panel of its own, with what is risky about it in plain words."""

    def __init__(self, page):
        super().__init__()
        self._page = page
        self.head, self.command, self.risk, self.source = say(size=11, weight=600), say(size=9.5), say(size=10, tone="fault"), say(size=10)
        self.command.setFont(mono(9.5))
        self.command.setObjectName("command")
        self.shelf = QScrollArea()  # a long command scrolls, and nothing of it is left out
        self.shelf.setWidget(self.command)
        self.shelf.setWidgetResizable(True)
        self.shelf.setFrameShape(QFrame.Shape.NoFrame)
        self.shelf.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.shelf.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.no, self.yes = page.button(page.w["cw_deny"], lambda: page.desk.answer(False)), page.button(page.w["cw_allow"], lambda: page.desk.answer(True), True)
        for widget in (self.head, self.shelf, self.risk, self.source):
            self.column.addWidget(widget)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.setContentsMargins(0, 5, 0, 0)
        row.addStretch()
        row.addWidget(self.no)
        row.addWidget(self.yes)
        self.column.addLayout(row)

    def ask(self, question: str) -> None:
        self.setVisible(bool(question))
        w, command, risk, source = self._page.w, *(getattr(question, part, "") for part in ("command", "risk", "source"))
        self.head.setText(w["cw_may_run"] if command and question.startswith("Mark wants to run a command") else str(question))
        self.command.setText(command)
        self.risk.setText(w["cw_careful"].format(w["risks"].get(risk, risk)) if risk else "")
        self.source.setText(w["cw_source"].format(source) if source else "")
        self.shelf.setVisible(bool(command))
        self.shelf.setFixedHeight(min(150, self.command.heightForWidth(max(200, self._page.width() - 110)) + 24) if command else 0)
        for widget in (self.risk, self.source):
            widget.setVisible(bool(widget.text()))


class PlusWarning(Card):
    """What Full+ access means, before it is turned on. The button works only after the box is ticked."""

    def __init__(self, page):
        super().__init__()
        w, self._page, self.folder = page.w, page, None
        self.words = say(size=10)
        self.sure = QCheckBox(w["cw_plus_sure"])
        self.sure.setFont(font(10, 600))
        self.sure.setObjectName("sure")
        self.sure.setCursor(Qt.CursorShape.PointingHandCursor)
        self.no, self.yes = page.button(w["cw_plus_no"], self.hide), page.button(w["cw_plus_yes"], self._yes, True)
        self.sure.toggled.connect(self.yes.setEnabled)
        for widget in (say(w["cw_plus_head"], 11.5, weight=600), self.words, say(w["cw_plus_still"], 9.5, "muted"), say(w["cw_plus_limits"], 9.5, "muted"), self.sure):
            self.column.addWidget(widget)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        row.addWidget(self.no)
        row.addWidget(self.yes)
        self.column.addLayout(row)
        self.hide()

    def ask(self, folder: Path) -> None:
        self.folder = folder
        self.words.setText(self._page.w["cw_plus_warn"].format(folder.name))
        self.sure.setChecked(False)
        self.yes.setEnabled(False)
        self.show()
        self.no.setFocus()

    def _yes(self) -> None:
        self.hide()
        if self.sure.isChecked() and self.folder == self._page.shown_folder:
            self._page.desk.set_plus(self.folder)
        self._page.renew()


class Choices(Card):
    """A question of Mark with a few answers. Another answer can be written below."""

    def __init__(self, page):
        super().__init__()
        self._page, self._now, self.buttons = page, [], []

    def offer(self, choices: list[str]) -> None:
        self.setVisible(bool(choices))
        if choices == self._now:
            return
        for button in self.buttons:
            button.hide()
            button.deleteLater()
        self._now, self.buttons = list(choices), []
        for text in choices:
            button = self._page.button(text.replace("&", "&&"), lambda t=text: self._page.desk.say(t))
            self.buttons.append(button)
            self.column.addWidget(button)


class Commands(Card):
    """What can be typed with a slash, or the project files that fit after an @, while one is being typed."""

    def __init__(self, page):
        super().__init__()
        self._page, self._now, self.rows = page, None, []
        self.column.setContentsMargins(6, 6, 6, 6)
        self.column.setSpacing(0)

    _AT = re.compile(r"(?:^|(?<=\s))@([^\s@]*)$")

    def match(self, text: str) -> None:
        """text is what stands before the cursor."""
        found = [c for c in ALL if c.startswith(text[1:])] if re.fullmatch(r"/[a-z]*", text) else []
        if not found and (m := self._AT.search(text)) and self._page.desk:
            found = [f"@{name}" for name in self._page.files_like(m[1])]
        self.setVisible(bool(found))
        if found == self._now:
            return
        for row in self.rows:
            row.hide()
            row.deleteLater()
        self._now, self.rows = found, []
        for name in found[:6]:
            row = Choice("\ue8a5", name[1:], menu=False) if name[0] == "@" else Choice("\ue756", f"/{name}", self._page.w["commands"][name], menu=False)
            row.clicked.connect(lambda _=False, n=name: self.take(n))
            self.rows.append(row)
            self.column.addWidget(row)

    def take(self, name: str = "") -> bool:
        name = name or (self._now or [""])[0]
        if not name:
            return False
        box = self._page.input
        if name[0] == "@":
            cursor = box.textCursor()
            before = box.toPlainText()[: cursor.position()]
            if m := self._AT.search(before):
                cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, len(m[0]))
                cursor.insertText(f"{name} ")
                box.setFocus()
            return True
        box.setPlainText(f"/{name} ")
        box.moveCursor(QTextCursor.MoveOperation.End)
        box.setFocus()
        return True


class CoworkerPage(QWidget):
    left, closed, resized = Signal(), Signal(), Signal()  # back to LUK, away with the glass, and larger or smaller

    def __init__(self, shell, w: dict[str, str]):
        super().__init__()
        self.shell, self.w, self._folder = shell, w, None
        self._blocks: list[list] = []  # [kind, content, widget]
        self._loading_since: float | None = None
        self._swap = ""  # the change under way, and "returning" also right after it, so that the icon stays blue until the page closes
        self._sheet: Popover | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 16)
        outer.setSpacing(0)

        self.mark = Orb(38)
        self.mark.mode, self.mark.loaded = "mark", 1.0
        self.name = Name()
        self.name.clicked.connect(self._projects)
        self.lock = Lock(LOCK, w["cw_full"], 32, 11)
        self.lock.clicked.connect(self._access)
        self.plus = Plus(w["cw_plus"])
        self.plus.clicked.connect(self._plus)
        self.more = Icon(MORE, w["cw_more"], 32, 11)
        self.more.clicked.connect(self._more)
        back, close = Icon(look.BACK, w["back"], 32, 11), Icon(look.CLOSE, w["hide"], 32, 9)
        back.clicked.connect(self.left)
        close.clicked.connect(self.closed)
        self.size_button = Icon(LARGER, w["cw_larger"], 32, 10)
        self.size_button.clicked.connect(self.resized)
        top = QWidget()  # the row that LUK's own pages have, with the project in the place of a title
        top.setFixedHeight(52)
        head = QHBoxLayout(top)
        head.setContentsMargins(9, 0, 9, 0)
        head.setSpacing(3)
        for widget in (back, self.mark, self.name, self.plus, self.lock, self.more, self.size_button, close):
            head.addWidget(widget, 1 if widget is self.name else 0)
        head.insertSpacing(3, 3)
        outer.addWidget(top)
        middle = QWidget()  # in a large window the talk stays as wide as is good to read
        middle.setMaximumWidth(_COLUMN)
        across = QHBoxLayout()
        across.setContentsMargins(18, 0, 14, 0)
        across.addStretch(1)
        across.addWidget(middle, 1000)
        across.addStretch(1)
        outer.addLayout(across, 1)
        column = QVBoxLayout(middle)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.plan = PlanBar(self._let_go)
        column.addWidget(self.plan)
        column.addSpacing(4)

        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setObjectName("feed")
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget()
        self.feed = QVBoxLayout(inside)
        self.feed.setContentsMargins(4, 4, 8, 10)
        self.feed.setSpacing(8)
        self.feed.addStretch()
        self.scroll.setWidget(inside)
        self._soft = QGraphicsOpacityEffect(opacity=1.0)  # the talk melts away at the edges that it goes under
        self.scroll.viewport().setGraphicsEffect(self._soft)
        self._edges = None
        self.find = QFrame()  # Ctrl+F: words in this talk
        self.find.setObjectName("composer")
        self.find.hide()
        self.wanted, self.found, self._hit = QLineEdit(), say(size=9.5, tone="muted"), -1
        self.wanted.setFont(font(10.5))
        self.wanted.setFrame(False)
        self.wanted.setPlaceholderText(w["cw_find"])
        self.wanted.setAccessibleName(w["cw_find"])
        self.wanted.setObjectName("ask")
        self.wanted.textChanged.connect(lambda _: self._look_for(True))
        self.wanted.returnPressed.connect(self._look_for)
        shut = Icon(look.CLOSE, w["hide"], 26, 8)
        shut.clicked.connect(lambda: self.search(False))
        looking = QHBoxLayout(self.find)
        looking.setContentsMargins(16, 5, 6, 5)
        for widget in (self.wanted, self.found, shut):
            looking.addWidget(widget, 1 if widget is self.wanted else 0)
        column.addWidget(self.find)
        column.addWidget(self.scroll, 1)
        self.changed = Changes(self)
        column.addWidget(self.changed, 1)
        self.empty = QWidget()
        self._rows = QVBoxLayout(self.empty)
        self._rows.setContentsMargins(0, 14, 0, 0)
        self._rows.setSpacing(2)
        column.addWidget(self.empty, 1)
        self._listed = None

        self.permission = Permission(self)
        self.activity = Activity(self)
        column.addWidget(self.activity)
        self.warning = PlusWarning(self)
        column.addWidget(self.warning)
        column.addWidget(self.permission)
        self.choices, self.commands = Choices(self), Commands(self)
        column.addWidget(self.choices)
        column.addWidget(self.commands)
        self.commands.hide()
        column.addSpacing(8)
        self.tray = Tray(w, lambda: self.desk.command("/plan"))
        column.addWidget(self.tray)
        box = QFrame()
        box.setObjectName("composer")
        self.input, self.send = Ask(), SendButton()
        self.input.sent.connect(self._send)
        self.input.tabbed = lambda: self.commands.isVisibleTo(self) and self.commands.take()
        self.input.textChanged.connect(self._aim)
        self.input.cursorPositionChanged.connect(self._suggest)
        self.input.pressed = self._pressed
        self.input.given.connect(self._given)
        self.attach = Icon(ADD, w["cw_attach"], 32, 11)
        self.attach.clicked.connect(self._attach)
        self.setAcceptDrops(True)
        self._recalled = 0  # how many of the user's messages back the box shows
        self._room = (0.0, "")  # when it was last counted how full Mark's memory is, and the words for it
        QShortcut(QKeySequence("Ctrl+F"), self, lambda: self.search(True), context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.send.clicked.connect(lambda: self.desk.pause() if self.send.kind == "stop" else self._send())
        line = QHBoxLayout(box)
        line.setContentsMargins(6, 5, 5, 5)
        line.setSpacing(6)
        line.addWidget(self.attach, 0, Qt.AlignmentFlag.AlignBottom)
        line.addWidget(self.input, 1, Qt.AlignmentFlag.AlignVCenter)
        line.addWidget(self.send, 0, Qt.AlignmentFlag.AlignBottom)
        column.addWidget(box)
        self.setFocusProxy(self.input)

        self.to_end = Icon(CHEVRON, w["cw_to_end"], 34, 9)
        self.to_end.setObjectName("to_end")
        self.to_end.setParent(self)
        self.to_end.hide()
        self.to_end.clicked.connect(self._jump)
        self._stick, self._easing = True, False
        self._follow = QTimer(self, interval=16)
        self._follow.timeout.connect(self._ease)
        self._beat = QTimer(self, interval=16)
        self._beat.timeout.connect(self._pulse)
        bar = self.scroll.verticalScrollBar()
        bar.valueChanged.connect(self._scrolled)
        bar.rangeChanged.connect(lambda *_: self._melt())
        bar.rangeChanged.connect(lambda *_: self._stick and not self._follow.isActive() and self._follow.start())
        self.renew()

    @property
    def desk(self):
        return self.shell.service.desk

    @staticmethod
    def button(text: str, act, main: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setFont(font(10, 600 if main else 400))
        button.setProperty("main", main)
        button.clicked.connect(lambda: act())
        return button

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._float()
        self._melt()

    def tell_size(self, large: bool) -> None:
        self.size_button.show_as(SMALLER if large else LARGER, self.w["cw_smaller" if large else "cw_larger"])

    def growing(self, on: bool) -> None:
        self._soft.setEnabled(not on)  # it costs a picture of its own for each frame

    def _melt(self) -> None:
        bar, tall = self.scroll.verticalScrollBar(), max(1, self.scroll.viewport().height())
        edges = (tall, bar.value() > 0, bar.value() < bar.maximum())
        if edges == self._edges:
            return
        self._edges = edges
        fade, clear, full = QLinearGradient(QPointF(0, 0), QPointF(0, tall)), QColor(0, 0, 0, 0), QColor(0, 0, 0)
        part = min(0.4, 22 / tall)
        for at, colour in ((0.0, clear if edges[1] else full), (part, full), (1 - part, full), (1.0, clear if edges[2] else full)):
            fade.setColorAt(at, colour)
        self._soft.setOpacityMask(fade)

    def _float(self) -> None:
        spot = self.scroll.geometry().translated(self.scroll.parentWidget().pos())
        self.to_end.move(spot.center().x() - 17, spot.bottom() - 42)
        self.to_end.raise_()

    # The switch from LUK to Mark

    def from_focus(self) -> None:
        """The icon begins as the cloud of Focus, and gold fills it."""
        self.mark.gold, self.mark.morph, self.mark.cloud.value = True, 0.0, 1.0

    def _pulse(self) -> None:
        """Each frame: breathe the Mark orb. While the big model loads, gold creeps over LUK's blue as far as the loading is, and it draws back
        when LUK returns."""
        desk, orb = self.desk, self.mark
        state = desk.state if desk else "off"
        if state in ("loading", "returning"):
            if self._swap != state:
                self._swap, self._loading_since = state, time.monotonic()
            part = (time.monotonic() - self._loading_since) / max(4.0, desk.expected_load if state == "loading" else desk.expected_return)
            part = 0.8 * part if part < 1 else 0.88 - 0.08 * math.exp(-4 * (part - 1))  # never quite there before the model is truly ready
            goal, share = (part, 0.12) if state == "loading" else (0.88 - part, 0.06)
            if state == "loading":
                self._tell_name()
        else:
            if state != "off":
                self._swap = ""
            self._loading_since = None
            goal, share = 0.0 if state == "planning" or self._swap == "returning" else 1.0, 0.06  # what is left flows in within a moment
        orb.morph += (goal - orb.morph) * share
        if orb.gold and orb.morph > 0.99:
            orb.gold = False  # it has arrived, and goes back into LUK's blue one day
        orb.advance(0.016, 0.0, 0.0, not look.animations_on())

    def showEvent(self, event) -> None:
        self._beat.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._beat.stop()
        self._swap = ""
        super().hideEvent(event)

    # What hangs on the header

    def _projects(self) -> None:
        sheet, here = Popover(self), self._folder or self.desk.place
        recent = self.desk.recent_projects()
        if recent:
            sheet.title(self.w["cw_recent"])
        for project in recent[:6]:
            folder = Path(project["folder"])
            sheet.add(Choice(FOLDER, project["name"], project["task"], folder == here), lambda f=folder: self._pick(f))
        if recent:
            sheet.rule()
        sheet.add(Choice(ADD, self.w["cw_new"]), lambda: self._pick(None))
        sheet.add(Choice(FOLDER, self.w["cw_folder_new"]), self._choose)
        self._open(sheet, self.name)

    def _access(self) -> None:
        w, sheet = self.w, Popover(self, 300)
        line, words = QWidget(), QVBoxLayout()
        row = QHBoxLayout(line)
        row.setContentsMargins(10, 6, 8, 2)
        head = say(w["cw_full"], 11, weight=600)
        head.setStyleSheet(f"color: {sheet_colours()[2]};")
        words.addWidget(head)
        row.addLayout(words, 1)
        switch = Switch(self.desk.full_access, w["cw_full"])
        switch.toggled.connect(self._set_full)
        row.addWidget(switch)
        sheet.column.addWidget(line)
        for text in (w["cw_full_on"], w["cw_full_still"]):
            about = say(text, 9.5)
            about.setStyleSheet(f"color: {sheet_colours()[3]};")
            about.setContentsMargins(10, 2, 10, 5)
            sheet.column.addWidget(about)
        self._open(sheet, self.lock, True)

    @property
    def shown_folder(self) -> Path | None:
        """The project that the page shows, or None for a new one."""
        return None if self._new or not self.desk else self._folder or self.desk.place

    def _plus(self) -> None:
        """One press turns it off. To turn it on, the warning comes first."""
        if self.plus.on:
            self.desk.set_plus(None)
            self.renew()
        elif self.warning.isVisibleTo(self):
            self.warning.hide()
        elif where := self.shown_folder:
            self.warning.ask(where)

    def _set_full(self, on: bool) -> None:
        self.desk.full_access = on
        self.renew()

    def _more(self) -> None:
        desk, w, sheet = self.desk, self.w, Popover(self, 250)
        if desk.result:
            sheet.add(Choice("\ue8a7", w["cw_open"].format(desk.result.name)), desk.open_result)
        if desk.place:
            sheet.add(Choice(FOLDER, w["cw_show"]), desk.show_folder)
        sheet.add(Choice(look.RULES, w["rules"]), lambda: self.shell.open_panel("rules"))
        if desk.lines and not self._elsewhere:
            sheet.add(Choice("\ue70f", w["cw_changes"]), lambda: self.show_changes(True))
            sheet.add(Choice("\ue721", w["cw_find"]), lambda: self.search(True))
            sheet.add(Choice("\ue74e", w["cw_save_talk"]), self._save_talk)
        if points := desk.points():
            sheet.add(Choice("\ue7a7", w["cw_back_to"]), lambda: self._go_back(points))
        if desk.on and desk.state in ("planning", "loading", "working", "waiting"):
            sheet.rule()
            sheet.add(Choice(STOP, w["cw_send_away"]), desk.finish)
        self._open(sheet, self.more, True)

    def _go_back(self, points: list[dict]) -> None:
        """The last messages. A press takes the files and the talk back to before that one."""
        sheet = Popover(self)
        sheet.title(self.w["cw_back_title"])
        for number, point in list(enumerate(points, 1))[-7:]:
            sheet.add(Choice("\ue7a7", point["said"].replace("\n", " ")[:60], time.strftime("%H:%M", time.localtime(point["at"]))), lambda n=number: self.desk.command(f"/rewind {n}"))
        self._open(sheet, self.more, True)

    def _open(self, sheet: Popover, source: QWidget, right: bool = False) -> None:
        self._sheet = sheet
        sheet.grow_from(source, right)

    def _pick(self, folder: Path | None) -> None:
        self.show_changes(False)
        self.search(False)
        if self.desk.on and folder == self.desk.folder:
            self._folder, self._new = None, False  # back to the talk that is open
        else:
            self._folder, self._new = folder, folder is None
            if folder and not self.desk.on:  # its talk can be read at once, and goes on with the next message
                self.desk.visit(folder)
                if self.desk.lines:
                    self._folder = None
        self.renew()
        self.input.setFocus()

    def _choose(self) -> None:
        if name := QFileDialog.getExistingDirectory(self, self.w["cw_folder_new"]):
            self._pick(Path(name))

    _new = False

    @property
    def _elsewhere(self) -> bool:
        """The user has chosen another project than the one that is open."""
        return bool(self.desk and self.desk.state in ("off", "waiting") and (self._folder or self._new))

    # Writing

    def _send(self) -> None:
        text, paths = self.input.toPlainText().strip(), list(self.tray.paths)
        if not text and not paths or not self.desk or not self.input.isEnabled():
            return
        here, folder, new = not self._elsewhere, self._folder, self._new
        if paths and not (text.startswith("/") and text[1:].split(" ")[0] in ALL):  # what hangs on a command stays for the next message
            base = self.desk.folder if here and (self.desk.on or self.desk.lines) else folder
            if not (taken := self.desk.attach(text, paths, base, base is None)):
                return  # the talk says why, and nothing of what was written is lost
            text, folder = taken
            self.tray.empty()
        self.input.clear()
        self._recalled = 0
        self._stick = True
        self.show_changes(False)
        self._folder, self._new = None, False
        if text.startswith("/") and self.desk.command(text, folder, new):
            self.renew()
        elif here and self.desk.on:
            self.desk.say(text)
        else:
            self.desk.switch(text, self.desk.folder if here and self.desk.lines and self.desk.folder else folder)

    def _aim(self) -> None:
        words, working = bool(self.input.toPlainText().strip() or self.tray.paths), bool(self.desk and self.desk.state == "working")
        stop = working and not words
        self._suggest()
        self.send.show_as("stop" if stop else "send", self.w["stop" if stop else "cw_send"], stop or words and self.input.isEnabled())

    def _suggest(self) -> None:
        self.commands.match(self.input.toPlainText()[: self.input.textCursor().position()])

    @property
    def elsewhere(self) -> bool:
        """Whether the page shows another project than the one Mark is in."""
        return self._elsewhere

    def files_like(self, words: str) -> list[str]:
        return self.desk.find_files(words, self._folder) if not self._new else []

    def _pressed(self, event) -> bool:
        """Keys that mean more here than in a plain box: Up and Down bring back earlier messages, Shift+Tab switches plan mode."""
        if event.key() == Qt.Key.Key_Backtab and self.desk:
            self.desk.command("/plan")
            return True
        if event.key() not in (Qt.Key.Key_Up, Qt.Key.Key_Down) or event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier or not self.desk:
            return False
        said = [text.partition("\x1f")[0] for who, text in self.desk.lines if who == "you"]
        if not self._recalled and self.input.toPlainText() or self._recalled and (self._recalled > len(said) or self.input.toPlainText() != said[-self._recalled]):
            self._recalled = 0
            return False  # the user moves through what they write
        at = self._recalled + (1 if event.key() == Qt.Key.Key_Up else -1)
        if 0 <= at <= len(said):
            self._recalled = at
            self.input.setPlainText(said[-at] if at else "")
            self.input.moveCursor(QTextCursor.MoveOperation.End)
        return True

    def escape(self) -> bool:
        """Closes what is open on this page, and then stops Mark. False if there is nothing of that."""
        if self.commands.isVisibleTo(self):
            self.commands.hide()
        elif self.warning.isVisibleTo(self):
            self.warning.hide()
        elif self.find.isVisibleTo(self):
            self.search(False)
        elif self.changed.isVisibleTo(self):
            self.show_changes(False)
        elif self.desk and self.desk.state == "working":
            self.desk.pause()
        else:
            return False
        return True

    # Files that go with a message

    def _attach(self) -> None:
        sheet = Popover(self, 220)
        sheet.add(Choice("\ue8a5", self.w["cw_attach_files"]), lambda: self._given([Path(p) for p in QFileDialog.getOpenFileNames(self, self.w["cw_attach"])[0]]))
        sheet.add(Choice(FOLDER, self.w["cw_attach_folder"]), lambda: self._given([Path(p) for p in [QFileDialog.getExistingDirectory(self, self.w["cw_attach"])] if p]))
        self._open(sheet, self.attach)

    def _given(self, what) -> None:
        self.tray.add(what) if isinstance(what, list) else self.tray.take(what)
        self._aim()
        self.input.setFocus()

    def dragEnterEvent(self, event) -> None:
        if self.input.isEnabled() and (event.mimeData().hasUrls() or event.mimeData().hasImage()):
            self.input.setPlaceholderText(self.w["cw_drop"])
            event.acceptProposedAction()

    def dragLeaveEvent(self, _event) -> None:
        self.renew()

    def dropEvent(self, event) -> None:
        if self.tray.take(event.mimeData()):
            event.acceptProposedAction()
        self.renew()
        self.input.setFocus()

    # What Mark changed, and what was said

    def show_changes(self, on: bool) -> None:
        if on:
            self.changed.show_all()
        if on != self.changed.isVisibleTo(self):
            self.changed.setVisible(on)
            self.renew()

    def undo(self, name: str) -> None:
        self.desk.undo_file(name)
        self.changed.show_all()

    def _edit(self, bubble: Bubble) -> None:
        """Back to before this message, which goes into the box again."""
        later = [b[2].words for b in self._blocks if b[0] == "you"][[b[2] for b in self._blocks if b[0] == "you"].index(bubble) + 1 :]
        same = [n for n, p in enumerate(self.desk.points(), 1) if p["said"].strip() == bubble.words[:2000].strip()]
        after = later.count(bubble.words)
        if after < len(same):
            self.desk.command(f"/rewind {same[-1 - after]}")
        else:  # too long ago to go back to, so it is only written again
            self.input.setPlainText(bubble.words)
        self.input.setFocus()

    def _save_talk(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, self.w["cw_save_talk"], str(Path.home() / f"{self.desk.place.name if self.desk.place else 'Mark'}.md"), "Markdown (*.md)")
        if name:
            Path(name).write_text(self.desk.talk_as_text(), encoding="utf-8")

    def search(self, on: bool) -> None:
        self.find.setVisible(on)
        if on:
            self.show_changes(False)
            self.wanted.setFocus()
            self.wanted.selectAll()
        else:
            self._clear_hits()
            self.input.setFocus()

    def _clear_hits(self) -> None:
        for label in self.scroll.widget().findChildren(QLabel):
            if label.hasSelectedText():
                label.setSelection(0, 0)

    def _look_for(self, fresh: bool = False) -> None:
        """Mark the next place, from the newest up."""
        self._clear_hits()
        words, places = self.wanted.text().strip().replace("\u0130", "i").lower(), []
        for _, _, widget in self._blocks if words else ():
            for label in [widget] if isinstance(widget, QLabel) else widget.findChildren(QLabel):
                if not label.isVisibleTo(self):
                    continue
                text = label.text()
                if label.textFormat() == Qt.TextFormat.RichText:
                    page = QTextDocument()
                    page.setHtml(text)
                    text = page.toPlainText()
                places += [(label, m.start()) for m in re.finditer(re.escape(words), text.replace("\u0130", "i").lower())]  # the Turkish capital would become two letters
        self._hit = len(places) - 1 if fresh or self._hit < 1 else min(self._hit, len(places)) - 1
        self.found.setText(f"{self._hit + 1}/{len(places)}" if places else self.w["cw_find_none"] if words else "")
        if places:
            label, at = places[self._hit]
            if label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse:
                label.setSelection(at, len(words))
            self._let_go()
            self.scroll.ensureWidgetVisible(label, 0, 60)

    # Following the conversation

    def _let_go(self) -> None:
        """The user opens something to read it, so the view stays where it is."""
        self._stick = False
        self._follow.stop()

    def _jump(self) -> None:
        self._stick = True
        self.to_end.hide()
        self._follow.start()

    def _scrolled(self, _value: int) -> None:
        self._melt()
        if self._easing:
            return
        bar = self.scroll.verticalScrollBar()
        self._stick = bar.value() >= bar.maximum() - 4  # follow again once they are back at the bottom
        self.to_end.setVisible(not self._stick)
        self._float()

    def _ease(self) -> None:
        """Let the view glide down to the newest line instead of jumping, and only while it sits at the bottom."""
        bar = self.scroll.verticalScrollBar()
        if not self._stick or bar.value() >= bar.maximum():
            self._follow.stop()
            return
        self._easing = True
        left = bar.maximum() - bar.value()
        bar.setValue(bar.value() + (max(1, int(left * 0.3)) if look.animations_on() else left))
        self._easing = False

    # What it shows

    def _tell_name(self) -> None:
        desk, w = self.desk, self.w
        if not desk:
            self.name.tell("Mark", w["loading"])
            return
        folder = desk.folder if (desk.on or desk.lines) and not self._elsewhere else self._folder
        status = w["cw_" + desk.state] if desk.on else w["cw_idle"]
        if not desk.ready:
            status = w["cw_missing"]
        elif desk.state == "loading":
            left = round(max(4.0, desk.expected_load) - (time.monotonic() - (self._loading_since or time.monotonic())))
            status = w["cw_switching"].format(left) if left > 0 else w["cw_switching_wait"]
        elif desk.state == "working" and desk.speed:
            status += f" \u00b7 {w['cw_speed'].format(round(desk.speed))}"
        if desk.on and desk.lines and not self._elsewhere and desk.state in ("working", "waiting"):
            if time.monotonic() - self._room[0] > 1:  # it counts the whole talk, so not with every word
                self._room = time.monotonic(), w["cw_memory"].format(min(100, desk.room()[2]))
            status += f" \u00b7 {self._room[1]}"
        self.name.tell(folder.name if folder else w["cw_new"], status)

    def renew(self) -> None:
        desk, w = self.desk, self.w
        on = bool(desk and desk.on)
        self.name.setEnabled(bool(desk) and desk.state in ("off", "waiting"))
        self._tell_name()
        self.mark.state = {"working": "thinking", "planning": "thinking", "loading": "loading", "returning": "loading"}.get(desk.state if desk else "off", "asleep")
        full = bool(desk and desk.full_access)
        self.lock.show_as(OPEN_LOCK if full else LOCK, f"{w['cw_full']}: {w['cw_on' if full else 'cw_off_short']}")
        self.lock.setVisible(bool(desk))
        self.more.setVisible(bool(desk))
        where = self.shown_folder
        plus = bool(where and desk.has_plus(where))
        self.plus.setVisible(bool(where))
        self.plus.tell(plus, w["cw_plus_off" if plus else "cw_plus"])
        if self.warning.folder != where:
            self.warning.hide()
        talk = bool(desk and desk.lines) and not self._elsewhere  # another project begins with a clean page
        steps = desk.plan if talk else []
        self.plan.setVisible(bool(steps))
        self.plan.set(steps, desk.done if talk else set())
        reading = self.changed.isVisibleTo(self)
        self.scroll.setVisible(talk and not reading)
        self.empty.setVisible(not talk and not reading)
        self.attach.setVisible(bool(desk))
        self.tray.plan(bool(desk and desk.plan_first))
        if talk:
            self._fill(self._group(list(desk.lines)[-_SHOWN:]))
        else:
            self._offer()
            self.to_end.hide()
        self.activity.renew()
        self.permission.ask(desk.question if desk else "")
        self.choices.offer(desk.choices if desk else [])
        if desk and desk.put_back:
            text, desk.put_back = desk.put_back, ""
            self.input.setPlainText(text)
        self.input.setPlaceholderText(w["cw_write"] if on and not self._elsewhere else w["cw_task"])
        self.input.setEnabled(bool(desk and desk.ready and desk.state != "returning"))
        self._aim()

    def _offer(self) -> None:
        """Nothing has been said yet: a question, and the way back into the last projects."""
        desk, w = self.desk, self.w
        recent = [] if self._folder or not desk else desk.recent_projects()[:3]
        last = desk.unfinished if desk and not desk.on and not self._folder else {}
        seen = (str(self._folder), str(recent), str(last), bool(desk))
        if seen == self._listed:
            return
        self._listed = seen
        while self._rows.count():
            if widget := self._rows.takeAt(0).widget():
                widget.hide()
                widget.deleteLater()
        for line in (say(w["cw_hello"], 18, weight=600, display=True), say(w["cw_in"].format(self._folder.name) if self._folder else w["cw_hello_more"], 10.5, "muted")):
            line.setContentsMargins(8, 0, 8, 0)
            self._rows.addWidget(line)
        self._rows.addSpacing(12)
        if last:
            row = Choice("\ue768", w["cw_resume"], last["task"], menu=False)
            row.clicked.connect(lambda: self.desk.resume())
            self._rows.addWidget(row)
        for project in recent:
            if last and project["folder"] == last["folder"]:
                continue
            row = Choice(FOLDER, project["name"], project["task"], menu=False)
            row.clicked.connect(lambda _=False, f=Path(project["folder"]): self._pick(f))
            self._rows.addWidget(row)
        self._rows.addStretch()

    def _group(self, lines: list) -> list[tuple]:
        """What belongs together stands together: steps in a row fold into one line, and the parts of a result make one card."""
        blocks: list[tuple] = []
        for who, text in lines:
            kind, content = {"you": "you", "luk": "mark", "fault": "fault"}.get(who, ""), text
            if who == "tool":
                name, _, about = text.partition(" ")
                if name in _SILENT:
                    continue
                kind, content = "steps", ((self.w["tools"].get(name, name.replace("_", " ")), about),)
            elif who == "note":
                sort, _, rest = text.partition(" ")
                if sort in ("allowed", "refused"):
                    kind, content = "steps", ((self.w["cw_" + sort], rest.split("\n\n")[0]),)
                else:
                    kind, content = "note", self.w["cw_" + sort].format(rest)
            elif who == "info":
                key, *parts = text.split("|")
                kind, content = "info", self.w["info"][key].format(*parts).replace(" ; ", "\n")
            elif who in ("made", "use", "untested"):
                kind, content = "result", ((who, text),)
            if blocks and kind in ("steps", "result") and blocks[-1][0] == kind and not (kind == "result" and who == "made"):
                blocks[-1] = (kind, blocks[-1][1] + content)
            elif kind:
                blocks.append((kind, content))
        return blocks

    def _make(self, kind: str) -> QWidget:
        if kind == "you":
            return Bubble(self.w["cw_copy"], self.w["cw_edit"], self._edit)
        if kind == "mark":
            return Message(self.w["cw_copy"])
        if kind == "steps":
            return Steps(self.w["cw_steps"], self._let_go)
        if kind == "result":
            return Result(self)
        label = say(size=9.5 if kind == "note" else 10.5, tone="muted" if kind in ("note", "info") else "fault")
        if kind == "note":
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        label.set = label.setText
        return label

    def _fill(self, blocks: list[tuple]) -> None:
        """Only what changed is touched, because this runs ten times a second while the model writes."""
        for i, (kind, content) in enumerate(blocks):
            if i < len(self._blocks) and self._blocks[i][0] != kind:
                self._drop(i)
            if i == len(self._blocks):
                self._blocks.append([kind, None, self._make(kind)])
                self.feed.insertWidget(i, self._blocks[i][2])
            if self._blocks[i][1] != content:
                self._blocks[i][1] = content
                self._blocks[i][2].set(content)
        self._drop(len(blocks))
        for kind, _, widget in self._blocks:
            if kind == "result":
                widget.offer(self.desk.result)

    def _drop(self, at: int) -> None:
        for _, _, widget in self._blocks[at:]:
            widget.hide()
            widget.deleteLater()
        del self._blocks[at:]
