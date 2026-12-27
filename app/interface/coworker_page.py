"""Where the user talks with Mark, the large model.

The conversation leads. The user's words stand in bubbles, Mark's stand plainly on the glass, what it does folds into one
quiet line, and code has panels of its own. Everything about the project hangs on its name in the upper left.
"""
import math
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QFileDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app.interface import look
from app.interface.look import Icon, Switch, font
from app.interface.orb import Orb
from app.interface.parts import (ADD, CHEVRON, FOLDER, LOCK, MORE, OPEN_LOCK, STOP, Ask, Bubble, Choice, Message, PlanBar, Popover, Pressable, SendButton, Steps, glyphs, gold,
                                 mono, say, sheet_colours)

_SHOWN = 80  # lines
LARGER, SMALLER = "\ue740", "\ue73f"
_COLUMN = 760  # the widest that a line of the conversation gets in a large window
_SILENT = ("mark_done", "ask_user")  # the plan and the question themselves show these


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
        for widget in (self.head, self.made, self.use, self.untested):
            self.column.addWidget(widget)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.setContentsMargins(0, 5, 0, 0)
        row.addWidget(self.open)
        row.addWidget(self.show_in)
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
        for widget in (back, self.mark, self.name, self.lock, self.more, self.size_button, close):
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
        column.addWidget(self.scroll, 1)
        self.empty = QWidget()
        self._rows = QVBoxLayout(self.empty)
        self._rows.setContentsMargins(0, 14, 0, 0)
        self._rows.setSpacing(2)
        column.addWidget(self.empty, 1)
        self._listed = None

        self.permission = Permission(self)
        column.addWidget(self.permission)
        column.addSpacing(8)
        box = QFrame()
        box.setObjectName("composer")
        self.input, self.send = Ask(), SendButton()
        self.input.sent.connect(self._send)
        self.input.textChanged.connect(self._aim)
        self.send.clicked.connect(lambda: self.desk.pause() if self.send.kind == "stop" else self._send())
        line = QHBoxLayout(box)
        line.setContentsMargins(16, 5, 5, 5)
        line.setSpacing(6)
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
        if desk.on and desk.state in ("planning", "loading", "working", "waiting"):
            sheet.rule()
            sheet.add(Choice(STOP, w["cw_send_away"]), desk.finish)
        self._open(sheet, self.more, True)

    def _open(self, sheet: Popover, source: QWidget, right: bool = False) -> None:
        self._sheet = sheet
        sheet.grow_from(source, right)

    def _pick(self, folder: Path | None) -> None:
        if self.desk.on and folder == self.desk.folder:
            self._folder, self._new = None, False  # back to the talk that is open
        else:
            self._folder, self._new = folder, folder is None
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
        text = self.input.toPlainText().strip()
        if not text or not self.desk or not self.input.isEnabled():
            return
        self.input.clear()
        self._stick = True
        if self.desk.on and not self._elsewhere:
            self.desk.say(text)
        else:
            folder, self._folder, self._new = self._folder, None, False
            self.desk.switch(text, folder)

    def _aim(self) -> None:
        words, working = bool(self.input.toPlainText().strip()), bool(self.desk and self.desk.state == "working")
        stop = working and not words
        self.send.show_as("stop" if stop else "send", self.w["stop" if stop else "cw_send"], stop or words and self.input.isEnabled())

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
        folder = desk.folder if desk.on and not self._elsewhere else self._folder
        status = w["cw_" + desk.state] if desk.on else w["cw_idle"]
        if not desk.ready:
            status = w["cw_missing"]
        elif desk.state == "loading":
            left = round(max(4.0, desk.expected_load) - (time.monotonic() - (self._loading_since or time.monotonic())))
            status = w["cw_switching"].format(left) if left > 0 else w["cw_switching_wait"]
        elif desk.state == "working" and desk.speed:
            status += f" \u00b7 {w['cw_speed'].format(round(desk.speed))}"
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
        talk = bool(desk and desk.lines) and not self._elsewhere  # another project begins with a clean page
        steps = desk.plan if talk else []
        self.plan.setVisible(bool(steps))
        self.plan.set(steps, desk.done if talk else set())
        self.scroll.setVisible(talk)
        self.empty.setVisible(not talk)
        if talk:
            self._fill(self._group(list(desk.lines)[-_SHOWN:]))
        else:
            self._offer()
            self.to_end.hide()
        self.permission.ask(desk.question if desk else "")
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
            elif who in ("made", "use", "untested"):
                kind, content = "result", ((who, text),)
            if blocks and kind in ("steps", "result") and blocks[-1][0] == kind and not (kind == "result" and who == "made"):
                blocks[-1] = (kind, blocks[-1][1] + content)
            elif kind:
                blocks.append((kind, content))
        return blocks

    def _make(self, kind: str) -> QWidget:
        if kind == "you":
            return Bubble()
        if kind == "mark":
            return Message(self.w["cw_copy"])
        if kind == "steps":
            return Steps(self.w["cw_steps"], self._let_go)
        if kind == "result":
            return Result(self)
        label = say(size=9.5 if kind == "note" else 10.5, tone="muted" if kind == "note" else "fault")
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
