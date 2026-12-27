"""The installer's window: a choice, the progress, and a start button. What it does is in steps.py."""
import os
import sys
import threading
from pathlib import Path

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(HERE))

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QColor, QIcon, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QFileDialog, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget  # noqa: E402

from app.interface import orb  # noqa: E402
from app.interface.look import Spring, font  # noqa: E402
from app.interface.models import AMBER, BLUE, CARD, EDGE, MUTED, RED, STYLE, TEXT, Agents, button, say, tint  # noqa: E402
from app.llm.models import Choice, for_mark, look  # noqa: E402
from installer import steps  # noqa: E402

class Option(QAbstractButton):
    """One of the two ways to install LUK, with what this PC says to it."""

    def __init__(self, name: str, about: str, size: str, gold: bool):
        super().__init__()
        self._name, self._about, self._size, self._gold = name, about, size, gold
        self._mood, self._why = "good", ""
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedHeight(104)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{name}. {about} {size}")

    def judge(self, mood: str, why: str) -> None:
        self._mood, self._why = mood, why
        self.setAccessibleDescription(why)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on, fine = self.isChecked(), self.isEnabled()
        painter.setBrush(QColor("#2A2F37" if self.isDown() or on else "#262A30" if self.underMouse() and fine else CARD))
        painter.setPen(QPen(QColor(BLUE if on else TEXT if self.hasFocus() else EDGE), 2 if on else 1))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 16, 16)
        painter.setOpacity(1.0 if fine else 0.45)
        orb.paint(painter, QPointF(44, 46), 20, orb.MARK if self._gold else orb.AWAKE, glyph="</>" if self._gold else "")
        painter.setPen(QColor(TEXT))
        painter.setFont(font(12.5, 600, True))
        painter.drawText(QRectF(80, 16, 300, 24), Qt.AlignmentFlag.AlignVCenter, self._name)
        painter.setPen(QColor(MUTED))
        painter.setFont(font(10))
        painter.drawText(QRectF(0, 16, self.width() - 20, 24), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self._size)
        painter.drawText(QRectF(80, 41, self.width() - 100, 22), Qt.TextFlag.TextWordWrap, self._about)
        painter.setOpacity(1.0)
        painter.setPen(QColor({"good": MUTED, "tight": AMBER, "bad": RED}[self._mood]))
        painter.setFont(font(9.5))
        painter.drawText(QRectF(80, 67, self.width() - 100, 22), Qt.AlignmentFlag.AlignVCenter, self._why)


class Track(QWidget):
    """How far a step is. Without a number a part of it glides from side to side."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(6)
        self._share, self._way, self.unknown = Spring(0.0, 0.4), 0.0, True

    def aim(self, share: float) -> None:
        self.unknown = share < 0
        if share < self._share.value - 0.05:
            self._share.value = max(0.0, share)
        self._share.target = max(0.0, share)

    def advance(self, dt: float) -> None:
        self._way = (self._way + dt / 1.8) % 1
        self._share.step(dt)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2C3037"))
        painter.drawRoundedRect(self.rect(), 3, 3)
        painter.setBrush(QColor(BLUE))
        if self.unknown:
            part = self.width() * 0.25
            at = (self.width() + part) * self._way - part
            painter.setClipRect(self.rect())
            painter.drawRoundedRect(QRectF(at, 0, part, 6), 3, 3)
        elif self._share.value > 0:
            painter.drawRoundedRect(QRectF(0, 0, max(6.0, self.width() * self._share.value), 6), 3, 3)


class Row(QWidget):
    """One step in the list: a mark for done, now or later, and its name."""

    def __init__(self, name: str):
        super().__init__()
        self.name, self.state = name, "later"
        self.setFixedHeight(28)

    def become(self, state: str) -> None:
        self.state = state
        self.setAccessibleName(f"{self.name}: {state}")
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = QPointF(9, 14)
        if self.state == "done":
            painter.setPen(QPen(QColor("#7DB1FF"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPolyline([middle + QPointF(-5, 0), middle + QPointF(-1.5, 3.5), middle + QPointF(5, -4)])
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(BLUE if self.state == "now" else RED if self.state == "stuck" else "#4A515A"))
            painter.drawEllipse(middle, 4, 4)
        painter.setPen(QColor(TEXT if self.state in ("now", "stuck") else MUTED))
        painter.setFont(font(10.5, 600 if self.state in ("now", "stuck") else 400))
        painter.drawText(QRectF(28, 0, self.width(), 28), Qt.AlignmentFlag.AlignVCenter, self.name)


class Installer(QWidget):
    told, ended = Signal(str, float, str), Signal(str)

    def __init__(self, folder: Path):
        super().__init__()
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle("Install LUK")
        self.setFixedSize(560, 640)
        self.setStyleSheet(STYLE)
        self.folder, self.setup, self._thread = folder, None, None
        self.pages = QStackedWidget()
        column = QVBoxLayout(self)
        column.setContentsMargins(32, 28, 32, 26)
        column.addWidget(self.pages)
        for page in (self._choice(), self._models(), self._progress(), self._end()):
            self.pages.addWidget(page)
        self.told.connect(self._tell)
        self.ended.connect(self._done)
        self._beat = QTimer(self, interval=16)
        self._beat.timeout.connect(self._advance)
        self._beat.start()
        self._check()

    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        return page, column

    def _choice(self) -> QWidget:
        page, column = self._page()
        column.addWidget(say("Install LUK", 22, 600, display=True))
        column.addSpacing(4)
        column.addWidget(say("A voice assistant that runs on this PC. The models are downloaded once from their makers, and after that your voice stays here.", 10.5, quiet=True))
        column.addSpacing(22)
        self.talk = Option("Talk", "LUK listens, answers, opens things, remembers and reminds you.", "about 20 GB", False)
        self.code = Option("Talk and code", "Also Mark, a larger model that builds software in a project folder.", "about 60 GB", True)
        for option in (self.talk, self.code):
            column.addWidget(option)
            column.addSpacing(12)
        column.addSpacing(4)
        self.pc = say("", 9.5, quiet=True)
        column.addWidget(self.pc)
        column.addSpacing(14)
        self.place = say("", 9.5, quiet=True)
        column.addWidget(self.place)
        column.addWidget(button("Choose another folder", self._choose, link=True), 0, Qt.AlignmentFlag.AlignLeft)
        column.addStretch()
        column.addWidget(say("This also installs Ollama, if it is missing, which runs the language model. LUK is free and open source under the MIT licence.", 9, quiet=True))
        column.addSpacing(14)
        line = QHBoxLayout()
        line.addStretch()
        self.go = button("Choose the models", self._next, main=True)
        line.addWidget(self.go)
        column.addLayout(line)
        return page

    def _models(self) -> QWidget:
        page, self.shelf = self._page()
        self.shelf.addWidget(say("Choose the models", 22, 600, display=True))
        self.shelf.addSpacing(4)
        self.shelf.addWidget(say("The recommended ones are free and stay on this PC. You can change all of this later in LUK\u2019s settings.", 10.5, quiet=True))
        self.shelf.addSpacing(16)
        self.agents = None
        self.trouble = say("", 9.5, quiet=True)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.trouble, 1)
        line.addWidget(button("Back", lambda: self.pages.setCurrentIndex(0)))
        line.addWidget(button("Install", self._begin, main=True))
        self.shelf.addSpacing(14)
        self.shelf.addLayout(line)
        return page

    def _next(self) -> None:
        """A card for each agent that was asked for. What was typed before stays, if only the folder changed."""
        roles = ["luk", "focus"] + (["mark"] if self.code.isChecked() else [])
        if not self.agents or [c.role for c in self.agents.cards] != roles:
            if self.agents:
                self.agents.hide()
                self.agents.deleteLater()
            weak = Choice() if for_mark(self.pc_seen) else Choice("luk")
            first = {"luk": Choice(), "focus": Choice("luk"), "mark": weak}
            self.agents = Agents(self.pc_seen, {r: first[r] for r in roles})
            self.agents.changed.connect(self._weigh)
            self.shelf.insertWidget(4, self.agents, 1)
        self._weigh()
        self.pages.setCurrentIndex(1)

    def _weigh(self) -> bool:
        need, free = steps.disk(self.agents.choices(), self.pc_seen), steps.room(self.folder)
        tint(self.trouble, "bad" if free < need else "")
        self.trouble.setText(f"Needs {need:.0f} GB, you have {free:.0f} GB free.")
        return free >= need

    def _progress(self) -> QWidget:
        page, column = self._page()
        column.addWidget(say("Installing", 22, 600, display=True))
        column.addSpacing(4)
        column.addWidget(say("You can use the PC meanwhile. If you close this window, the next start goes on from here.", 10.5, quiet=True))
        column.addSpacing(22)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(2)
        column.addLayout(self.rows)
        column.addSpacing(20)
        self.track = Track()
        column.addWidget(self.track)
        column.addSpacing(10)
        self.detail = say("", 9.5, quiet=True)
        self.detail.setMinimumHeight(56)
        self.detail.setAlignment(Qt.AlignmentFlag.AlignTop)
        column.addWidget(self.detail)
        column.addStretch()
        line = QHBoxLayout()
        line.addStretch()
        self.again = button("Try again", self._work, main=True)
        line.setSpacing(8)
        line.addWidget(button("Cancel", self.close))
        line.addWidget(self.again)
        column.addLayout(line)
        return page

    def _end(self) -> QWidget:
        page, column = self._page()
        column.addStretch(2)
        self.orb = orb.Orb(120)
        self.orb.state, self.orb.loaded = "asleep", 1.0
        column.addWidget(self.orb, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addSpacing(18)
        for label in (say("LUK is ready", 22, 600, display=True), say("Start it and say \u201cHey LUK\u201d. It appears as a small round icon at the top of the screen. The first start takes a minute.", 10.5, quiet=True)):
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(label)
            column.addSpacing(6)
        column.addSpacing(18)
        column.addWidget(button("Start LUK", self._start, main=True), 0, Qt.AlignmentFlag.AlignHCenter)
        column.addStretch(3)
        return page

    # The choice

    def _check(self) -> None:
        pc = self.pc_seen = look()
        for option, kind in ((self.talk, "talk"), (self.code, "code")):
            option.judge(*steps.verdict(pc, kind))
        if not self.code.isChecked():
            self.talk.setChecked(True)
        card = f"{pc.card} with {pc.vram:.0f} GB" if pc.card else "no NVIDIA card"
        self.pc.setText(f"This PC: {card}, {pc.ram:.0f} GB of memory, {steps.room(self.folder):.0f} GB free.")
        self.place.setText(f"Goes to {self.folder}")

    def _choose(self) -> None:
        if name := QFileDialog.getExistingDirectory(self, "Where should LUK go?", str(self.folder.parent)):
            self.folder = Path(name) if Path(name).name.lower() == "luk" else Path(name) / "LUK"
            self._check()

    # The work

    def _begin(self) -> None:
        if not self._weigh() or not self.agents.check():
            return
        self.agents.keep_keys()
        self.setup = steps.Setup(self.folder, self.agents.choices(), HERE, self.told.emit)
        for name, _ in self.setup.steps():
            self.rows.addWidget(Row(name))
        self.pages.setCurrentIndex(2)
        self._work()

    def _work(self) -> None:
        self.again.hide()
        tint(self.detail)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            self.setup.run()
            self.ended.emit("")
        except steps.Stopped:
            pass
        except steps.Trouble as error:
            self.ended.emit(str(error))
        except Exception as error:  # noqa: BLE001 - the user has to see what went wrong
            self.ended.emit(f"{type(error).__name__}: {error}")

    def _list(self) -> list[Row]:
        return [self.rows.itemAt(i).widget() for i in range(self.rows.count())]

    def _tell(self, step: str, share: float, detail: str) -> None:
        names = [r.name for r in self._list()]
        for i, row in enumerate(self._list()):
            state = "done" if i < names.index(step) else "now" if row.name == step else "later"
            if row.state != state:
                row.become(state)
        self.track.aim(share)
        self.detail.setText(detail)

    def _done(self, trouble: str) -> None:
        if not trouble:
            self.pages.setCurrentIndex(3)
            return
        for row in self._list():
            if row.state == "now":
                row.become("stuck")
        self.track.aim(0)
        tint(self.detail, "bad")
        self.detail.setText(trouble)
        self.again.show()

    def _advance(self) -> None:
        if self.pages.currentIndex() == 2:
            self.track.advance(0.016)
        elif self.pages.currentIndex() == 3:
            self.orb.advance(0.016, 0.0, 0.0, False)

    def _start(self) -> None:
        steps.start(self.folder)
        self.close()

    def closeEvent(self, event) -> None:
        if self.setup:
            self.setup.cancel()
        event.accept()


def main() -> None:
    app = QApplication(sys.argv[:1])
    app.setWindowIcon(QIcon(str(HERE / "app" / "interface" / "luk.ico")))
    window = Installer(Path(os.environ["LOCALAPPDATA"]) / "LUK")
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
