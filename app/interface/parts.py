"""The pieces that Mark's screens and the instructions are made of. They take their ink from the glass, like everything else."""
import re

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QSizePolicy, QVBoxLayout, QWidget

from app.interface import look
from app.interface.look import Icon, Spring, font

CHEVRON, FOLDER, SEND, STOP, MORE, LOCK, OPEN_LOCK, COPY, CHECK, ADD = "\ue70d", "\ue8b7", "\ue74a", "\ue71a", "\ue712", "\ue72e", "\ue785", "\ue8c8", "\ue73e", "\ue710"
BLUE = QColor("#2466E0")
FENCE = re.compile(r"```([^\n`]*)\n(.*?)(?:\n?```|\Z)", re.S)  # one that is still being written counts too


def gold() -> QColor:
    return QColor("#F0C25C" if look.ink is look.WHITE else "#8A5A0C")


def sheet_colours() -> tuple[str, str, str, str, str]:
    """Ground, edge, text, quiet text and the row under the pointer, for a sheet that lies on dark or on bright glass."""
    return (look.GROUND, look.EDGE, look.TEXT, look.MUTED, look.OVER) if look.ink is look.WHITE else ("#FBFBFC", "#D3D6DB", "#15171A", "#565C64", "#E9EBEF")


def glyphs(points: float) -> QFont:
    f = QFont()
    f.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
    f.setPointSizeF(points)
    return f


def mono(points: float) -> QFont:
    f = QFont()
    f.setFamilies(["Cascadia Mono", "Consolas"])
    f.setPointSizeF(points)
    return f


def say(text: str = "", size: float = 11, tone: str = "", weight: int = 400, display: bool = False) -> QLabel:
    label = QLabel(text, wordWrap=True, textFormat=Qt.TextFormat.PlainText)
    label.setFont(font(size, weight, display))
    label.setProperty("tone", tone)
    return label


class Line(QWidget):
    """One line of text that ends in dots when there is no room."""

    def __init__(self, size: float, weight: int = 400, muted: bool = False):
        super().__init__()
        self._text, self._muted = "", muted
        self.setFont(font(size, weight))
        self.setFixedHeight(self.fontMetrics().height() + 2)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def setText(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.setAccessibleName(text)
            self.updateGeometry()
            self.update()

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self._text) + 2, self.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(20, self.height())

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setPen(QColor(look.ink.muted if self._muted else look.ink.text))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter, self.fontMetrics().elidedText(self._text, Qt.TextElideMode.ElideRight, self.width()))


class Pressable(QAbstractButton):
    """A quiet row that answers on the press."""

    def __init__(self, name: str = ""):
        super().__init__()
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def ground(self, painter: QPainter, base: QColor | None = None, radius: float = 10) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isDown() or self.underMouse() or self.hasFocus():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(base or look.ink.thin(40 if self.isDown() else 20))
            painter.drawRoundedRect(QRectF(self.rect()), radius, radius)


class Reveal(QWidget):
    """Opens and closes from its upper edge, and can be turned round half way."""

    def __init__(self, inside: QWidget):
        super().__init__()
        self.inside, self.open = inside, False
        inside.setParent(self)
        self._tall = Spring(0.0, 0.3)
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._step)
        self.setFixedHeight(0)

    def _wanted(self) -> int:
        return max(self.inside.heightForWidth(self.width()) if self.inside.hasHeightForWidth() else 0, self.inside.minimumSizeHint().height())

    def show_it(self, on: bool, at_once: bool = False) -> None:
        self.open, self._tall.target = on, float(self._wanted() if on else 0)
        if at_once or not look.animations_on():
            self._tall.value = self._tall.target
            self._place()
        else:
            self._timer.start()

    def _step(self) -> None:
        if not self._tall.step(0.016):
            self._timer.stop()
        self._place()

    def _place(self) -> None:
        self.setFixedHeight(round(self._tall.value))

    def resizeEvent(self, _event) -> None:
        tall = self._wanted()
        self.inside.setGeometry(0, 0, self.width(), tall)
        if self.open and not self._timer.isActive() and tall != self.height():
            self._tall.value = self._tall.target = float(tall)
            QTimer.singleShot(0, self._place)

    def fresh(self) -> None:
        if self.open:
            self.show_it(True, True)


class Hover(QWidget):
    """Shows small buttons over itself while the pointer is there. They take no room."""

    def __init__(self):
        super().__init__()
        self.tools: list[Icon] = []

    def tool(self, glyph: str, name: str, act) -> Icon:
        icon = Icon(glyph, name, 26, 9)
        icon.setParent(self)
        icon.hide()
        icon.clicked.connect(lambda: act())
        self.tools.append(icon)
        return icon

    def copier(self, name: str, text) -> None:
        icon = self.tool(COPY, name, lambda: (QGuiApplication.clipboard().setText(text()), icon.show_as(CHECK, name), QTimer.singleShot(1400, icon, lambda: icon.show_as(COPY, name))))

    def lay(self, right: int, top: int) -> None:
        for icon in self.tools:
            right -= 27
            icon.move(right, top)
            icon.raise_()

    def enterEvent(self, _event) -> None:
        for icon in self.tools:
            icon.show()

    def leaveEvent(self, _event) -> None:
        for icon in self.tools:
            icon.hide()


class Bubble(Hover):
    """What the user wrote: on the right, in a bubble, with the names of what was attached below it. It can be copied, and changed and sent again."""

    def __init__(self, copy: str = "", edit: str = "", changed=None):
        super().__init__()
        self.words = self.files = ""
        if changed:
            self.tool("\ue70f", edit, lambda: changed(self))
        self.copier(copy, lambda: self.words)
        self.text = say(size=11)
        self.text.setObjectName("bubble")
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 6, 0, 2)
        row.addStretch(1)
        row.addWidget(self.text)

    def set(self, text: str) -> None:
        self.words, _, self.files = text.partition("\x1f")
        self.text.setText("\n".join(filter(None, (self.words, self.files and f"[{self.files}]"))))
        self._fit()

    def _fit(self) -> None:
        most = max(120, round(self.width() * 0.8))
        wide = max(self.text.fontMetrics().horizontalAdvance(line) for line in self.text.text().split("\n")) + 30
        self.text.setFixedWidth(min(most, wide))
        self.lay(self.width() - self.text.width() - 4, 9)

    def resizeEvent(self, event) -> None:
        self._fit()
        super().resizeEvent(event)


class Code(QFrame):
    """A panel of code with its language and a button that copies it."""

    def __init__(self, copy: str):
        super().__init__()
        self.setObjectName("code")
        self.language, self.text = say(size=9, tone="muted"), say(size=9.5)
        self.text.setFont(mono(9.5))
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.copy = Icon(COPY, copy, 26, 9)
        self.copy.clicked.connect(self._copied)
        head = QHBoxLayout()
        head.addWidget(self.language, 1)
        head.addWidget(self.copy)
        column = QVBoxLayout(self)
        column.setContentsMargins(14, 5, 8, 12)
        column.setSpacing(2)
        column.addLayout(head)
        column.addWidget(self.text)

    def _copied(self) -> None:
        QGuiApplication.clipboard().setText(self.text.text())
        self.copy.show_as(CHECK, self.copy.accessibleName())
        QTimer.singleShot(1400, self.copy, lambda: self.copy.show_as(COPY, self.copy.accessibleName()))

    def set(self, language: str, code: str) -> None:
        self.language.setText(language.strip() or "code")
        self.text.setText(code)


def rich(text: str) -> str:
    """The little formatting that a model uses in a chat: bold, code in a line, and lists."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"`([^`\n]+)`", r'<span style="font-family:Cascadia Mono,Consolas; font-size:10pt;">\1</span>', text)
    text = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?m)^#{1,4} +(.+)$", r"<b>\1</b>", text)
    text = re.sub(r"(?m)^[-*] +", "\u2022&nbsp; ", text)
    return f'<div style="line-height:112%;">{text.replace(chr(10), "<br>")}</div>'


class Message(Hover):
    """What Mark says: plain words on the glass, with code in panels."""

    def __init__(self, copy: str):
        super().__init__()
        self._copy, self._parts, self.words = copy, [], ""
        self.copier(copy, lambda: self.words)
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(0, 2, 0, 2)
        self._column.setSpacing(8)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.lay(self.width(), self.height() - 27)

    def set(self, text: str) -> None:
        self.words = text
        parts, at = [], 0
        for found in FENCE.finditer(text):
            parts += [("words", text[at : found.start()].strip()), ("code", found[1], found[2].rstrip())]
            at = found.end()
        parts = [p for p in [*parts, ("words", text[at:].strip())] if p[1] or p[0] == "code"]
        for i, part in enumerate(parts):
            if i < len(self._parts) and self._parts[i][0] != part[0]:
                self._cut(i)
            if i == len(self._parts):
                widget = Code(self._copy) if part[0] == "code" else say(size=11)
                if part[0] == "words":
                    widget.setTextFormat(Qt.TextFormat.RichText)
                    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                self._column.addWidget(widget)
                self._parts.append((part[0], widget, None))
            kind, widget, shown = self._parts[i]
            if shown != part:
                widget.set(*part[1:]) if kind == "code" else widget.setText(rich(part[1]))
                self._parts[i] = (kind, widget, part)
        self._cut(len(parts))

    def _cut(self, at: int) -> None:
        for _, widget, _ in self._parts[at:]:
            widget.hide()
            widget.deleteLater()
        del self._parts[at:]


class Fold(Pressable):
    """A line that stands for many. It turns its arrow when it opens."""

    def __init__(self):
        super().__init__()
        self.left, self.right, self._turn = "", "", Spring(0.0, 0.3)
        self.setFixedHeight(26)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._step)

    def sizeHint(self) -> QSize:
        return QSize(120, 26)

    def tell(self, left: str, right: str) -> None:
        if (left, right) != (self.left, self.right):
            self.left, self.right = left, right
            self.setAccessibleName(f"{left} {right}")
            self.update()

    def turn(self, open_: bool) -> None:
        self._turn.target = float(open_)
        self._timer.start()

    def _step(self) -> None:
        if not look.animations_on():
            self._turn.value = self._turn.target
        if not self._turn.step(0.016):
            self._timer.stop()
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lit = QColor(look.ink.text if self.underMouse() or self.hasFocus() else look.ink.muted)
        painter.setPen(lit)
        painter.save()
        painter.translate(6, 13)
        painter.rotate(-90 + 90 * self._turn.value)
        painter.setFont(glyphs(7))
        painter.drawText(QRectF(-8, -8, 16, 16), Qt.AlignmentFlag.AlignCenter, CHEVRON)
        painter.restore()
        painter.setFont(font(9.5, 600))
        painter.drawText(QRectF(20, 0, self.width(), 26), Qt.AlignmentFlag.AlignVCenter, self.left)
        at = 20 + painter.fontMetrics().horizontalAdvance(self.left) + 10
        painter.setFont(font(9.5))
        painter.setPen(QColor(look.ink.muted))
        painter.drawText(QRectF(at, 0, self.width() - at, 26), Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(self.right, Qt.TextElideMode.ElideRight, round(self.width() - at)))


class Steps(QWidget):
    """What Mark did between two sentences: one line, and a click opens the list."""

    def __init__(self, count: str, opened):
        super().__init__()
        self._count = count
        self.fold, self._list = Fold(), say(size=9.5, tone="muted")
        self._list.setContentsMargins(20, 0, 0, 6)
        self._list.setTextFormat(Qt.TextFormat.RichText)
        self.reveal = Reveal(self._list)
        self.fold.clicked.connect(lambda: (opened(), self.fold.turn(not self.reveal.open), self.reveal.show_it(not self.reveal.open)))
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.fold)
        column.addWidget(self.reveal)

    def set(self, steps: tuple) -> None:
        last = steps[-1]
        self.fold.tell(self._count.format(len(steps)) if len(steps) > 1 else last[0], f"{last[0]}  {last[1]}".strip() if len(steps) > 1 else last[1])
        rows = "".join(f'<div style="line-height:145%;"><b>{verb}</b>&nbsp; {rest.replace("&", "&amp;").replace("<", "&lt;")}</div>' for verb, rest in steps)
        self._list.setText(rows)
        self.reveal.fresh()


class PlanBar(QWidget):
    """How far the plan is, in one look. A click shows its steps."""

    def __init__(self, opened):
        super().__init__()
        self._steps, self._done = [], set()
        self.fold, self._list = Fold(), say(size=10)
        self._list.setTextFormat(Qt.TextFormat.RichText)
        self._list.setContentsMargins(20, 2, 0, 8)
        self.reveal = Reveal(self._list)
        self.fold.clicked.connect(lambda: (opened(), self.fold.turn(not self.reveal.open), self.reveal.show_it(not self.reveal.open)))
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 7, 0, 0)
        column.setSpacing(1)
        column.addWidget(self.fold)
        column.addWidget(self.reveal)

    def set(self, steps: list[str], done: set[int]) -> None:
        if (steps, done) == (self._steps, self._done):
            return
        fresh = list(steps) != self._steps
        self._steps, self._done = list(steps), set(done)
        now = next((n for n in range(1, len(steps) + 1) if n not in done), 0)
        self.fold.tell(f"{len(done)}/{len(steps)}", steps[now - 1] if now else "\u2713")
        self._list.setText("".join(f'<div style="line-height:150%; color:{look.ink.muted if n in done else look.ink.text};">{"\u2713" if n in done else "\u2022"}&nbsp;&nbsp;{"<b>" if n == now else ""}{s.replace("&", "&amp;").replace("<", "&lt;")}{"</b>" if n == now else ""}</div>' for n, s in enumerate(steps, 1)))
        self.reveal.fresh()
        if fresh and steps and not self.reveal.open:  # a new list shows itself, and the user can fold it
            self.fold.turn(True)
            self.reveal.show_it(True)
        self.update()

    def paintEvent(self, _event) -> None:
        if not self._steps:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        each = (self.width() - 4 * (len(self._steps) - 1)) / len(self._steps)
        for n in range(len(self._steps)):
            painter.setBrush(gold() if n + 1 in self._done else look.ink.thin(50))
            painter.drawRoundedRect(QRectF(n * (each + 4), 1, each, 3), 1.5, 1.5)


class Ask(QPlainTextEdit):
    """A box that grows with the text. Enter sends, Shift+Enter makes a new line."""

    sent = Signal()
    given = Signal(object)  # files, a picture or a very long text that was pasted or dropped
    tabbed = staticmethod(lambda: False)  # whether Tab was used up
    pressed = staticmethod(lambda event: False)  # whether the page has used the key
    LONG = 4000  # letters: a longer text that is pasted becomes a file

    def __init__(self):
        super().__init__()
        self.setFont(font(11))
        self.setObjectName("ask")
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTabChangesFocus(True)
        self.document().setDocumentMargin(0)
        self.setViewportMargins(0, 3, 0, 0)
        self.textChanged.connect(self._grow)
        self._grow()

    def _grow(self) -> None:
        lines = min(6, max(1, round(self.document().size().height())))
        self.setFixedHeight(self.fontMetrics().lineSpacing() * lines + 6)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._grow()

    def canInsertFromMimeData(self, source) -> bool:
        return source.hasImage() or source.hasUrls() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:
        if any(u.isLocalFile() for u in source.urls()) or source.hasImage() and not source.hasText() or len(source.text()) > self.LONG:
            self.given.emit(source)
        else:
            super().insertFromMimeData(source)

    def keyPressEvent(self, event) -> None:
        if self.pressed(event):
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.sent.emit()
            return
        if event.key() == Qt.Key.Key_Tab and self.tabbed():
            return
        super().keyPressEvent(event)


class SendButton(QAbstractButton):
    """Sends what is written, and stops Mark while nothing is."""

    def __init__(self):
        super().__init__()
        self.kind = "send"
        self.setFixedSize(32, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def show_as(self, kind: str, name: str, on: bool) -> None:
        if (kind, on) != (self.kind, self.isEnabled()):
            self.kind = kind
            self.setEnabled(on)
            self.update()
        self.setAccessibleName(name)
        self.setToolTip(name)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(16, 16)
        if self.isDown():
            painter.scale(0.92, 0.92)
        painter.setPen(QPen(look.ink.thin(200), 1.5) if self.hasFocus() else Qt.PenStyle.NoPen)
        stop = self.kind == "stop"
        painter.setBrush(QColor(look.ink.text) if stop else BLUE.lighter(112) if self.underMouse() and self.isEnabled() else BLUE if self.isEnabled() else look.ink.thin(34))
        painter.drawEllipse(QRectF(-15, -15, 30, 30))
        if stop:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(look.BLACK.text if look.ink is look.WHITE else look.WHITE.text))
            painter.drawRoundedRect(QRectF(-5, -5, 10, 10), 2.5, 2.5)
            return
        painter.setFont(glyphs(10.5))
        painter.setPen(QColor("#FFFFFF") if self.isEnabled() else QColor(look.ink.muted))
        painter.drawText(QRectF(-15, -15, 30, 30), Qt.AlignmentFlag.AlignCenter, SEND)


class Choice(Pressable):
    """A row of a list: a sign, a name, a line about it, and a tick on the one in use. On glass it takes its ink, in a menu that of the menu."""

    def __init__(self, glyph: str, name: str, about: str = "", chosen: bool = False, menu: bool = True):
        super().__init__(name)
        self._glyph, self._name, self._about, self._chosen, self._menu = glyph, name, about, chosen, menu
        self.setFixedHeight(50 if about else 38)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(280, self.height())

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        self.ground(painter, QColor(sheet_colours()[4]) if self._menu else None)
        text, muted = (QColor(sheet_colours()[2]), QColor(sheet_colours()[3])) if self._menu else (QColor(look.ink.text), QColor(look.ink.muted))
        tall, at = self.height(), 44 if self._menu else 36
        room = self.width() - at - (30 if self._chosen else 12)
        painter.setFont(glyphs(12))
        painter.setPen(muted)
        painter.drawText(QRectF(10 if self._menu else 6, 0, 22, tall), Qt.AlignmentFlag.AlignCenter, self._glyph)
        painter.setPen(text)
        painter.setFont(font(10.5, 600 if self._about else 400))
        box = QRectF(at, 7 if self._about else 0, room, 19 if self._about else tall)
        painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(self._name, Qt.TextElideMode.ElideRight, round(room)))
        if self._about:
            painter.setFont(font(9.5))
            painter.setPen(muted)
            painter.drawText(QRectF(at, 25, room, 18), Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(self._about, Qt.TextElideMode.ElideRight, round(room)))
        if self._chosen:
            painter.setFont(glyphs(10))
            painter.setPen(QColor("#6FA8FF" if look.ink is look.WHITE else BLUE) if self._menu else text)
            painter.drawText(QRectF(self.width() - 32, 0, 24, tall), Qt.AlignmentFlag.AlignCenter, CHECK)


class Popover(QWidget):
    """A small sheet that grows out of what was pressed. A click beside it or Escape closes it."""

    SHADE = 18

    def __init__(self, parent: QWidget, wide: int = 312):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFixedWidth(wide + 2 * self.SHADE)
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(*[self.SHADE + 7] * 4)
        self.column.setSpacing(1)
        self._there = Spring(1.0, 0.22)
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._step)

    def add(self, row: QAbstractButton, act) -> None:
        row.clicked.connect(lambda: (self.close(), act()))
        self.column.addWidget(row)

    def title(self, text: str) -> None:
        label = QLabel(text)
        label.setFont(font(9.5, 600))
        label.setStyleSheet(f"color: {sheet_colours()[3]}; background: transparent;")
        label.setContentsMargins(10, 5, 0, 4)
        self.column.addWidget(label)

    def rule(self) -> None:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {sheet_colours()[1]}; margin: 0 10px;")
        self.column.addSpacing(5)
        self.column.addWidget(line)
        self.column.addSpacing(5)

    def grow_from(self, source: QWidget, right: bool = False) -> None:
        self.adjustSize()
        spot = source.mapToGlobal(QPoint(source.width() - self.width() + self.SHADE if right else -self.SHADE, source.height() + 4 - self.SHADE))
        screen = (source.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        spot.setX(min(max(spot.x(), screen.left() - self.SHADE), screen.right() - self.width() + self.SHADE))
        if spot.y() + self.height() - self.SHADE > screen.bottom():
            spot.setY(source.mapToGlobal(QPoint()).y() - self.height() + self.SHADE - 4)
        self._goal = spot
        if look.animations_on():
            self._there.value = 0.0
            self._timer.start()
        self._place()
        self.show()

    def _place(self) -> None:
        self.setWindowOpacity(min(1.0, max(0.0, self._there.value)))
        self.move(self._goal.x(), self._goal.y() - round(8 * (1 - self._there.value)))

    def _step(self) -> None:
        if not self._there.step(0.016):
            self._timer.stop()
        self._place()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(self.rect()).adjusted(self.SHADE, self.SHADE, -self.SHADE, -self.SHADE)
        painter.setPen(Qt.PenStyle.NoPen)
        for grow in range(self.SHADE - 4, 0, -2):
            painter.setBrush(QColor(0, 0, 0, 9))
            painter.drawRoundedRect(body.adjusted(-grow, -grow + 3, grow, grow + 3), 16 + grow, 16 + grow)
        painter.setBrush(QColor(sheet_colours()[0]))
        painter.setPen(QPen(QColor(sheet_colours()[1]), 1))
        painter.drawRoundedRect(body.adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)


class Tabs(QWidget):
    """Two or three sides of one page. The chosen one slides under its name."""

    chosen = Signal(int)

    def __init__(self, names: list[str], at: int = 0, ink=None):
        super().__init__()
        self._names, self.at, self._down, self._own = names, at, -1, ink  # its own ink on a surface that is not the glass
        self._x = Spring(float(at), 0.3)
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._step)
        self.setFixedHeight(34)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def choose(self, at: int) -> None:
        if at == self.at or not 0 <= at < len(self._names):
            return
        self.at, self._x.target = at, float(at)
        self._timer.start()
        self.chosen.emit(at)

    def _step(self) -> None:
        if not look.animations_on():
            self._x.value = self._x.target
        if not self._x.step(0.016):
            self._timer.stop()
        self.update()

    def mousePressEvent(self, event) -> None:
        self.choose(int(event.position().x() * len(self._names) / max(1, self.width())))

    def keyPressEvent(self, event) -> None:
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        self.choose(self.at + step) if step else super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:
        painter, ink = QPainter(self), self._own or look.ink
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(ink.thin(120), 1) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(ink.thin(20))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 17, 17)
        each = self.width() / len(self._names)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink.thin(52))
        painter.drawRoundedRect(QRectF(self._x.value * each + 3, 3, each - 6, 28), 14, 14)
        for i, name in enumerate(self._names):
            painter.setFont(font(10, 600 if i == self.at else 400))
            painter.setPen(QColor(ink.text if i == self.at else ink.muted))
            painter.drawText(QRectF(i * each, 0, each, 34), Qt.AlignmentFlag.AlignCenter, name)
