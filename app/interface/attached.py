"""What hangs on the box where the user writes to Mark: attached files, and the list of what Mark changed."""
import html
import tempfile
from pathlib import Path

from PySide6.QtCore import QMimeData, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImageReader, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from app.coworker.files import PICTURES
from app.interface import look
from app.interface.look import CLOSE, Icon, font
from app.interface.parts import FOLDER, Fold, Pressable, Reveal, glyphs, mono, say

_FILE = "\ue8a5"
_LINES = 400  # of one file's diff


class Chip(Pressable):
    """One thing that goes with the next message. A press takes it away."""

    def __init__(self, name: str, remove: str, glyph: str = _FILE, picture: Path | None = None):
        super().__init__(f"{remove}: {name}")
        self.setToolTip(f"{remove}: {name}")
        self._glyph, self._picture = glyph, QPixmap()
        self._name = self.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, 150)
        self.setFont(font(9.5))
        if picture:
            reader = QImageReader(str(picture))
            size = reader.size()
            if size.isValid() and size.width() * size.height() < 60_000_000:
                reader.setScaledSize(size.scaled(QSize(52, 52), Qt.AspectRatioMode.KeepAspectRatioByExpanding))
                self._picture = QPixmap.fromImage(reader.read())
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self._name) + 62, 32)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(look.ink.thin(52 if self.underMouse() or self.hasFocus() else 32))
        painter.drawRoundedRect(QRectF(self.rect()), 10, 10)
        if self._picture.isNull():
            painter.setFont(glyphs(11))
            painter.setPen(QColor(look.ink.muted))
            painter.drawText(QRectF(4, 0, 26, 32), Qt.AlignmentFlag.AlignCenter, self._glyph)
        else:
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(3, 3, 26, 26), 7, 7)
            painter.setClipPath(shape)
            painter.drawPixmap(QRectF(3, 3, 26, 26), self._picture, QRectF((self._picture.width() - 52) / 2, (self._picture.height() - 52) / 2, 52, 52))
            painter.setClipping(False)
        painter.setFont(self.font())
        painter.setPen(QColor(look.ink.text))
        painter.drawText(QRectF(34, 0, self.width() - 58, 32), Qt.AlignmentFlag.AlignVCenter, self._name)
        painter.setFont(glyphs(7))
        painter.setPen(QColor(look.ink.muted))
        painter.drawText(QRectF(self.width() - 25, 0, 20, 32), Qt.AlignmentFlag.AlignCenter, CLOSE)


class Tray(QScrollArea):
    """The chips above the box. It is gone while there are none."""

    def __init__(self, w: dict[str, str], unplan):
        super().__init__(widgetResizable=True)
        self._w, self._unplan, self.paths, self._plan = w, unplan, [], False
        self._own = Path()  # where pasted pictures and texts wait
        self._pasted = 0
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        inside = QWidget()
        self._row = QHBoxLayout(inside)
        self._row.setContentsMargins(0, 0, 0, 6)
        self._row.setSpacing(6)
        self.setWidget(inside)
        self.setFixedHeight(38)
        self.hide()

    def wheelEvent(self, event) -> None:
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - event.angleDelta().y() // 3)

    def take(self, source: QMimeData) -> bool:
        """Files, a picture or a long text from the clipboard or from a drop. False if there is nothing of that in it."""
        paths = [Path(u.toLocalFile()) for u in source.urls() if u.isLocalFile()]
        if not paths and (source.hasImage() or source.text()):
            if not self._own.name:
                self._own = Path(tempfile.mkdtemp(prefix="luk-"))
            self._pasted += 1
            path = self._own / (f"picture-{self._pasted}.png" if source.hasImage() and not source.hasText() else f"pasted-{self._pasted}.txt")
            if path.suffix == ".png":
                if not source.imageData().save(str(path), "PNG"):
                    return False
            else:
                path.write_text(source.text(), encoding="utf-8")
            paths = [path]
        self.add(paths)
        return bool(paths)

    def add(self, paths: list[Path]) -> None:
        self.paths += [p for p in dict.fromkeys(paths) if p.exists() and p not in self.paths]
        self._lay()

    def plan(self, on: bool) -> None:
        if on != self._plan:
            self._plan = on
            self._lay()

    def drop(self, path: Path) -> None:
        self.paths = [p for p in self.paths if p != path]
        self._lay()

    def empty(self) -> None:
        for path in self.paths:
            if self._own.name and path.parent == self._own:  # it is in the project now
                path.unlink(missing_ok=True)
        self.paths = []
        self._lay()

    def _lay(self) -> None:
        while self._row.count():
            if widget := self._row.takeAt(0).widget():
                widget.hide()
                widget.deleteLater()
        if self._plan:
            chip = Chip(self._w["cw_plan_on"], self._w["cw_remove"], "\ue9d5")
            chip.clicked.connect(lambda: self._unplan())
            self._row.addWidget(chip)
        for path in self.paths:
            chip = Chip(path.name, self._w["cw_remove"], FOLDER if path.is_dir() else _FILE, path if path.suffix.lower() in PICTURES else None)
            chip.clicked.connect(lambda _=False, p=path: self.drop(p))
            self._row.addWidget(chip)
        self._row.addStretch()
        self.setVisible(bool(self._plan or self.paths))


def coloured(diff: str, most: int = _LINES) -> str:
    """A diff as rich text: what came is green, what went is red."""
    bright = look.ink is look.WHITE
    came, gone = ("#7FD99A", "#F2938C") if bright else ("#14693A", "#A3211A")
    rows = []
    for line in diff.split("\n")[2:][:most]:
        colour = came if line.startswith("+") else gone if line.startswith("-") else look.ink.muted
        rows.append(f'<span style="color:{colour}; white-space:pre-wrap;">{html.escape(line) or "&nbsp;"}</span>')
    return "<br>".join(rows)


class FileChange(QFrame):
    """One changed file. A press shows what changed in it, and a button takes it back."""

    def __init__(self, page, name: str, state: str, diff: str):
        super().__init__()
        self.setObjectName("card")
        w, body = page.w, diff.split("\n")[2:]
        plus, minus = sum(line.startswith("+") for line in body), sum(line.startswith("-") for line in body)
        self.fold, self.undo = Fold(), page.button(w["cw_undo"], lambda: page.undo(name))
        self.fold.tell(name, f"{w['cw_new_file' if state == 'new' else 'cw_' + state]}   +{plus} \u2212{minus}")
        self._diff, self._text = diff, say(size=9)
        self._text.setFont(mono(9))
        self._text.setTextFormat(Qt.TextFormat.RichText)
        self._text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._more = w["cw_cut"].format(_LINES) if len(body) > _LINES else ""
        self._none = w["cw_no_text"]
        self.reveal = Reveal(self._text)
        self.fold.clicked.connect(self._turn)
        row = QHBoxLayout()
        row.addWidget(self.fold, 1)
        row.addWidget(self.undo)
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 6, 8, 6)
        column.addLayout(row)
        column.addWidget(self.reveal)

    def _turn(self) -> None:
        if not self._text.text():  # only now, because a large diff takes a moment
            self._text.setText((coloured(self._diff) + (f"<br>{html.escape(self._more)}" if self._more else "")) if self._diff else html.escape(self._none))
        self.fold.turn(not self.reveal.open)
        self.reveal.show_it(not self.reveal.open)


class Changes(QScrollArea):
    """All files that Mark changed in this project, in the place of the talk."""

    def __init__(self, page):
        super().__init__(widgetResizable=True)
        self._page = page
        self.setObjectName("feed")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget()
        self._column = QVBoxLayout(inside)
        self._column.setContentsMargins(4, 4, 8, 10)
        self._column.setSpacing(8)
        self.setWidget(inside)
        self.files: list[FileChange] = []
        self.hide()

    def show_all(self) -> None:
        while self._column.count():
            item = self._column.takeAt(0)
            if widget := item.widget():
                widget.hide()
                widget.deleteLater()
        w = self._page.w
        head = QWidget()
        row = QHBoxLayout(head)
        row.setContentsMargins(4, 0, 0, 0)
        row.addWidget(say(w["cw_changes"], 13, weight=600), 1)
        close = Icon(CLOSE, w["back"], 30, 9)
        close.clicked.connect(lambda: self._page.show_changes(False))
        row.addWidget(close)
        self._column.addWidget(head)
        self.files = [FileChange(self._page, *change) for change in self._page.desk.changed_files()]
        for file in self.files:
            self._column.addWidget(file)
        if not self.files:
            self._column.addWidget(say(w["cw_no_changes"], 10.5, "muted"))
        self._column.addStretch()


def span(seconds: float, forms: list[str]) -> str:
    """How long, in words that can be read at a glance: 12 s, 4 min 12 s, 1 h 5 min."""
    whole = int(seconds)
    if whole < 60:
        return forms[0].format(whole)
    return forms[1].format(whole // 60, whole % 60) if whole < 3600 else forms[2].format(whole // 3600, whole % 3600 // 60)


class Activity(QWidget):
    """Under the talk: how long Mark has been at work, and beside it what it does at this moment."""

    def __init__(self, page):
        super().__init__()
        self._page, self.time, self.what, self._waits = page, "", "", False
        self.setFixedHeight(28)
        self._clock = QTimer(self, interval=250)  # four times a second, so that no second is skipped
        self._clock.timeout.connect(self.renew)
        self.hide()

    def renew(self) -> None:
        desk, w = self._page.desk, self._page.w
        state = desk.state if desk and desk.on and desk.lines and not self._page.elsewhere else ""
        time, what, waits = "", "", state != "working"
        if state in ("working", "asking") or state == "waiting" and desk.ended:
            time = span(desk.worked, w["cw_span"])
        if state == "working":
            name, _, about = desk.now.partition(" ")
            full, _, bare = w["doing"].get(name, w["tools"].get(name, name.replace("_", " "))).partition("|")
            about = " ".join(about.split()).rsplit("/", 1)[-1] if name in ("read_file", "write_file", "edit_file", "delete_file", "run_python", "look_at_page", "try_page", "look_at_picture") else " ".join(about.split())
            what = full.replace("{}", about) if about or not bare else bare
        elif state == "asking":
            what = w["cw_needs_yes"]
        elif state == "waiting" and desk.ended:
            time, what = "", w["cw_ended"][desk.ended].format(time)
        elif state == "waiting" and desk.worked:
            time, what = span(desk.worked, w["cw_span"]), w["cw_needs_answer"]
        if (time, what, waits) != (self.time, self.what, self._waits):
            self.time, self.what, self._waits = time, what, waits
            self.setAccessibleName(f"{time} {what}".strip())
            self.update()
        self.setVisible(bool(what))
        if state == "working" and self.isVisible():
            self._clock.start() if not self._clock.isActive() else None
        else:
            self._clock.stop()

    def showEvent(self, _event) -> None:
        self.renew()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        at, middle = 6, Qt.AlignmentFlag.AlignVCenter
        if self.time:
            painter.setFont(font(10, 600))
            painter.setPen(QColor(look.ink.text))
            painter.drawText(QRectF(at, 0, self.width(), 28), middle, self.time)
            at += painter.fontMetrics().horizontalAdvance("".join("0" if c.isdigit() else c for c in self.time)) + 12  # so that the words beside it stand still
        painter.setFont(font(10, 600 if self._waits and self.time else 400))
        painter.setPen(QColor(look.ink.text if self._waits else look.ink.muted))
        painter.drawText(QRectF(at, 0, self.width() - at - 6, 28), middle, painter.fontMetrics().elidedText(self.what, Qt.TextElideMode.ElideMiddle, self.width() - at - 6))
