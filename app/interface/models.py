"""The choice of the language models, one card for each agent. The installer shows it as a page, and LUK's settings as a window of its own."""
import threading
from pathlib import Path

from PySide6.QtCore import QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.interface import look, orb
from app.interface.look import font
from app.interface.parts import Tabs
from app.llm import models
from app.llm.models import Choice

BACK, CARD, EDGE, TEXT, MUTED, BLUE, AMBER, RED = "#17191D", "#22252A", "#353A41", "#F4F6F8", "#A9B0B9", "#2F7BEA", "#F0C25C", "#FF9C8F"
STYLE = f"""
#window, #content {{ background: {BACK}; }}
QLabel {{ color: {TEXT}; background: transparent; }}
QLabel[quiet="true"] {{ color: {MUTED}; }}
QLabel[bad="true"] {{ color: {RED}; }}
QLabel[care="true"] {{ color: {AMBER}; }}
#agent {{ background: {CARD}; border: 1px solid {EDGE}; border-radius: 16px; }}
QPushButton {{ color: {TEXT}; background: {CARD}; border: 1px solid {EDGE}; border-radius: 17px; min-height: 32px; padding: 0 20px; }}
QPushButton:hover {{ background: #2C3037; }}
QPushButton:pressed {{ background: #383D45; }}
QPushButton:focus {{ border-color: {TEXT}; }}
QPushButton[main="true"] {{ background: #2466E0; border: 1px solid #2466E0; }}
QPushButton[main="true"]:hover {{ background: #3373EA; }}
QPushButton[main="true"]:pressed {{ background: #1C55BF; }}
QPushButton[main="true"]:focus {{ border-color: white; }}
QPushButton:disabled, QPushButton[main="true"]:disabled {{ color: #6D747D; background: {CARD}; border-color: {CARD}; }}
QPushButton[link="true"] {{ background: transparent; border: none; color: #7DB1FF; padding: 0; min-height: 20px; text-align: left; }}
QPushButton[link="true"]:hover, QPushButton[link="true"]:focus {{ text-decoration: underline; }}
QLineEdit, QComboBox {{ color: {TEXT}; background: {BACK}; border: 1px solid {EDGE}; border-radius: 9px; min-height: 32px; padding: 0 10px; selection-background-color: #2466E0; }}
QLineEdit:focus, QComboBox:focus, QComboBox:on {{ border-color: {BLUE}; }}
QComboBox QLineEdit {{ border: none; background: transparent; padding: 0; min-height: 0; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ color: {TEXT}; background: {CARD}; border: 1px solid {EDGE}; outline: none; selection-background-color: #35506F; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #4A515A; border-radius: 4px; min-height: 40px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; height: 0; }}
"""
ABOUT = {"luk": ("LUK", "Talks with you and controls the PC."), "mark": ("Mark", "Writes software in a project folder."), "focus": ("Focus", "Does at once what you type.")}
WAYS = {"suggested": "Recommended", "luk": "LUK\u2019s model", "own": "My own", "api": "API"}


def say(text: str = "", size: float = 10.5, weight: int = 400, quiet: bool = False, display: bool = False) -> QLabel:
    label = QLabel(text, wordWrap=True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setFont(font(size, weight, display))
    label.setProperty("quiet", quiet)
    return label


def button(text: str, act, main: bool = False, link: bool = False) -> QPushButton:
    made = QPushButton(text)
    made.setFont(font(10, 600 if main else 400))
    made.setProperty("main", main)
    made.setProperty("link", link)
    made.setCursor(Qt.CursorShape.PointingHandCursor)
    made.clicked.connect(lambda: act())
    return made


def tint(label: QLabel, kind: str = "") -> None:
    """"bad" for a fault, "care" for something to know first."""
    for name in ("bad", "care"):
        label.setProperty(name, name == kind)
    label.style().unpolish(label)
    label.style().polish(label)


class Box(QComboBox):
    """A list to choose from. The style sheet takes Windows' own arrow away, so it draws one."""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(MUTED), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x, y = self.width() - 16.0, self.height() / 2
        painter.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])

    def wheelEvent(self, event) -> None:
        event.ignore()  # the page scrolls, and no choice changes by accident


class Face(QWidget):
    """The icon of an agent."""

    def __init__(self, role: str, size: int = 34):
        super().__init__()
        self._role = role
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        painter, middle = QPainter(self), QPointF(self.width() / 2, self.height() / 2)
        if self._role == "focus":
            orb.drift(painter, middle, self.width() * 0.43, 1.0)
            return
        gold = self._role == "mark"
        orb.paint(painter, middle, self.width() * 0.43, orb.MARK if gold else orb.AWAKE, glyph="</>" if gold else "")


class Agent(QFrame):
    """One agent and its model."""

    changed, listed = Signal(), Signal(object)

    def __init__(self, page, role: str, choice: Choice):
        super().__init__()
        self.setObjectName("agent")
        self.role, self._page, self._t = role, page, page.t
        t, (name, about) = self._t, ABOUT[role]
        self.ways = ["suggested", "own", "api"] if role == "luk" else ["luk", "own", "api"] if role == "focus" else ["suggested", "luk", "own", "api"]
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(16, 14, 16, 16)
        self.column.setSpacing(0)
        top, words = QHBoxLayout(), QVBoxLayout()
        top.setSpacing(12)
        words.setSpacing(0)
        words.addWidget(say(name, 12.5, 600, display=True))
        words.addWidget(say(t(about), 9.5, quiet=True))
        top.addWidget(Face(role))
        top.addLayout(words, 1)
        self.column.addLayout(top)
        self.column.addSpacing(12)
        self.tabs = Tabs([t(WAYS[w]) for w in self.ways], self.ways.index(choice.source), look.WHITE)
        self.tabs.setAccessibleName(name)
        self.tabs.chosen.connect(lambda _: self._turn())
        self.column.addWidget(self.tabs)
        self.column.addSpacing(12)
        self.about, self.note = say(size=10.5), say(size=9.5, quiet=True)
        self.column.addWidget(self.about)
        self.column.addSpacing(2)
        self.column.addWidget(self.note)
        self.own, self.api = self._own(choice), self._api(choice)
        self.column.addWidget(self.own)
        self.column.addWidget(self.api)
        self.fault = say(size=9.5)
        tint(self.fault, "bad")
        self.fault.hide()
        self.column.addWidget(self.fault)
        self.listed.connect(self._listed)
        self._turn(quiet=True)

    @property
    def source(self) -> str:
        return self.ways[self.tabs.at]

    # The two forms

    def _field(self, column: QVBoxLayout, name: str, *widgets: QWidget) -> None:
        line, label = QHBoxLayout(), say(self._t(name), 10, quiet=True)
        label.setFixedWidth(174)
        line.setSpacing(8)
        line.addWidget(label)
        for widget in widgets:
            widget.setFont(font(10))
            widget.setAccessibleName(self._t(name))
            line.addWidget(widget, 1)
        column.addLayout(line)

    @staticmethod
    def _names(text: str, hint: str) -> QComboBox:
        box = Box()
        box.setEditable(True)
        box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        box.setCurrentText(text)
        box.lineEdit().setPlaceholderText(hint)
        box.setMinimumContentsLength(8)
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        return box

    def _form(self) -> tuple[QWidget, QVBoxLayout]:
        form = QWidget()
        column = QVBoxLayout(form)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        return form, column

    def _own(self, choice: Choice) -> QWidget:
        t, (form, column) = self._t, self._form()
        mine = choice if choice.source == "own" else Choice()
        self.model = self._names(mine.model, t("A name from ollama.com, or hf.co/\u2026"))
        for name, size in self._page.have:
            self.model.addItem(name)
            self.model.setItemData(self.model.count() - 1, f"{size:.1f} GB", Qt.ItemDataRole.ToolTipRole)
        self.model.setCurrentText(mine.model)
        self.model.currentTextChanged.connect(lambda _: self.changed.emit())
        self._field(column, "Model", self.model)
        if self.role == "mark":
            column.addWidget(button(t("Choose a .gguf file"), self._file, link=True), 0, Qt.AlignmentFlag.AlignLeft)
        self.context, self.layers = Box(), QLineEdit(str(mine.layers) if mine.layers >= 0 else "", placeholderText=t("Automatic"))
        usual = models.CODER_CONTEXT if self.role == "mark" else 8192
        for size in sorted({4096, 8192, 16384, 32768, 65536, mine.context or usual}):
            self.context.addItem(f"{size:,}" + (f"  ({t('Recommended').lower()})" if size == usual else ""), size)
        self.context.setCurrentIndex(self.context.findData(mine.context or usual))
        if self.role != "focus":
            self._field(column, "Memory for the talk", self.context)
            self._field(column, "Layers on the graphics card", self.layers)
        return form

    def _api(self, choice: Choice) -> QWidget:
        t, (form, column) = self._t, self._form()
        mine = choice if choice.source == "api" else Choice()
        self.address = self._names("", "https://")
        for name, address in models.SERVICES.items():
            self.address.addItem(address)
            self.address.setItemData(self.address.count() - 1, name, Qt.ItemDataRole.ToolTipRole)
        self.address.setCurrentText(mine.address)
        self.key = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.there = self._names(mine.model, "")
        self.ask, self.answer = button(t("Show its models"), self._list, link=True), say(size=9.5, quiet=True)
        self._field(column, "Address", self.address)
        self._field(column, "Key", self.key)
        self._field(column, "Model", self.there)
        line = QHBoxLayout()
        line.addWidget(self.ask)
        line.addWidget(self.answer, 1)
        column.addLayout(line)
        self.address.currentTextChanged.connect(lambda _: (self._privacy(), self.changed.emit()))
        self.there.currentTextChanged.connect(lambda _: self.changed.emit())
        return form

    def _file(self) -> None:
        if name := QFileDialog.getOpenFileName(self, self._t("Choose a .gguf file"), str(Path.home()), "GGUF (*.gguf)")[0]:
            self.model.setCurrentText(name)

    def _list(self) -> None:
        """Ask the server for its models. That also tells whether the key is right."""
        from app.llm import api

        address, key = self.address.currentText().strip(), self.key.text().strip()
        if fault := api.fault(address):
            self.listed.emit(fault)
            return
        self.ask.setEnabled(False)
        tint(self.answer)
        self.answer.setText(self._t("Asking\u2026"))

        def work() -> None:
            try:
                found = api.models(address, key)
            except Exception as error:  # noqa: BLE001 - whatever it is, the user reads it beside the button
                found = str(error)
            try:
                self.listed.emit(found)
            except RuntimeError:
                pass  # the window is gone

        threading.Thread(target=work, daemon=True).start()

    def _listed(self, found) -> None:
        self.ask.setEnabled(True)
        bad = isinstance(found, str)
        tint(self.answer, "bad" if bad else "")
        self.answer.setText(self._t(found) if bad else self._t("The key works. {0} models.").format(len(found)))
        if not bad:
            now = self.there.currentText()
            self.there.clear()
            self.there.addItems(found)
            self.there.setCurrentText(now)

    # What it says

    def _privacy(self) -> None:
        from app.llm.api import is_local
        from app.security.vault import key

        address = self.address.currentText().strip()
        near = is_local(address)
        self.key.setPlaceholderText(self._t("Saved in Windows") if address and key(address) else "")
        self.note.setText(self._t("What you say or write to {0} stays on this PC." if near else "What you say or write to {0} goes to this service, and it may cost money. The key is kept by Windows and never stands in a file.").format(ABOUT[self.role][0]))
        tint(self.note, "" if near else "care")

    def _turn(self, quiet: bool = False) -> None:
        t, pc, source = self._t, self._page.pc, self.source
        self.own.setVisible(source == "own")
        self.api.setVisible(source == "api")
        self.about.setVisible(source == "suggested")
        self.fault.hide()
        tint(self.note)
        if source == "suggested":
            pick = models.for_luk(pc) if self.role == "luk" else models.for_mark(pc)
            if pick:
                got = any(n == pick.model for n, _ in self._page.have) or self.role == "mark" and self._page.mark_here
                self.about.setText(pick.title + ("" if got else " \u00b7 " + t("{0} to download").format(f"{pick.size:.1f} GB")))
                self.note.setText(" ".join([t(pick.why), t("Keeps {0} words or so in mind.").format(f"{round(pick.context * 0.7, -3):,.0f}")] + ([] if pick.measured else [t("Not tested on a card like yours.")])))
            else:
                self.about.hide()
                self.note.setText(t("This PC is too small for the recommended model. It needs 32 GB of memory and an NVIDIA card with 8 GB."))
                tint(self.note, "care")
        elif source == "luk":
            self.note.setText(t("Nothing more to download, and no wait when you change between them." if self.role == "focus" else "Nothing more to download. A small model builds simple things, and gives up sooner on large ones."))
        elif source == "own":
            self.note.setText(t("It has to be able to use tools.") + (" " + t("On an 8 GB card a second model means a wait at every change.") if self.role == "focus" else ""))
        else:
            self._privacy()
        self.note.setContentsMargins(0, 0, 0, 10 if source in ("own", "api") else 0)
        if not quiet:
            self.changed.emit()

    def choice(self) -> Choice:
        if self.source == "own":
            layers = self.layers.text().strip()
            return Choice("own", self.model.currentText().strip(), "", self.context.currentData(), int(layers) if layers.isdigit() else -1)
        if self.source == "api":
            return Choice("api", self.there.currentText().strip(), self.address.currentText().strip().rstrip("/"))
        return Choice(self.source)

    def show_fault(self, text: str) -> None:
        self.fault.setText(self._t(text))
        self.fault.setContentsMargins(0, 10, 0, 0)
        self.fault.setVisible(bool(text))


class Agents(QScrollArea):
    """The cards of all agents under each other."""

    changed = Signal()

    def __init__(self, pc: models.PC, now: dict[str, Choice], mark_here: bool = False):
        super().__init__(widgetResizable=True)
        self.pc, self.have, self.mark_here = pc, models.installed(), mark_here
        self.t = str
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("content")
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 12, 0)
        column.setSpacing(12)
        self.cards = [Agent(self, role, choice) for role, choice in now.items()]
        for card in self.cards:
            card.changed.connect(self.changed)
            column.addWidget(card)
        column.addStretch()
        self.setWidget(content)

    def sizeHint(self) -> QSize:
        return QSize(496, 460)

    def choices(self) -> dict[str, Choice]:
        return {card.role: card.choice() for card in self.cards}

    def check(self) -> bool:
        """Show what is missing in the cards, and bring the first of them into view."""
        first = None
        for card in self.cards:
            fault = models.problem(card.role, card.choice(), self.pc)
            if not fault and card.role == "mark" and card.source == "suggested" and self.mark_here is None:
                fault = "The recommended files for Mark are not here. The installer fetches them."
            card.show_fault(fault)
            first = first or (card if fault else None)
        if first:
            QTimer.singleShot(0, lambda: self.ensureWidgetVisible(first.fault))
        return not first

    def keep_keys(self) -> None:
        """Give the keys to Windows, each for its own address."""
        from app.security import vault

        for card in self.cards:
            if card.source == "api" and (key := card.key.text().strip()):
                vault.keep(card.choice().address, key)
                card.key.clear()


class ModelsWindow(QWidget):
    """The same choice later on, from LUK's settings."""

    told, ended = Signal(float, str), Signal(object)

    def __init__(self, service, restart, roles: tuple = ("luk", "focus", "mark")):
        super().__init__()
        from app.coworker.server import files

        s = service.settings
        self._service, self._restart, self._stop, self._busy = service, restart, threading.Event(), False
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("luk.ico"))))
        self.setStyleSheet(STYLE)
        self.resize(560, 720)
        now = models.choices(s)
        here = all(p is None or p.exists() for p in files(type(s)()))
        self.agents = Agents(models.look(), {r: now[r] for r in roles}, here or None)
        t = self.agents.t
        self.setWindowTitle(t("Models"))
        column = QVBoxLayout(self)
        column.setContentsMargins(32, 26, 20, 24)
        column.setSpacing(0)
        column.addWidget(say(t("Models"), 22, 600, display=True))
        column.addSpacing(4)
        column.addWidget(say(t("Each agent can have a model of its own."), 10.5, quiet=True))
        column.addSpacing(18)
        column.addWidget(self.agents, 1)
        column.addSpacing(14)
        self.news = say(size=9.5, quiet=True)
        self.save = button(t("Save and restart LUK"), self._save, main=True)
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 12, 0)
        line.setSpacing(8)
        line.addWidget(self.news, 1)
        line.addWidget(button(t("Cancel"), self.close))
        line.addWidget(self.save)
        column.addLayout(line)
        self.told.connect(lambda _, words: self.news.setText(words))
        self.ended.connect(self._ended)

    def _save(self) -> None:
        if self._busy or not self.agents.check():
            return
        self._busy = True
        self.save.setEnabled(False)
        self.agents.keep_keys()
        chosen, have = self.agents.choices(), {n for n, _ in self.agents.have}
        tint(self.news)

        def work() -> None:
            try:
                for name in models.pulls(chosen, self.agents.pc):
                    if name not in have and f"{name}:latest" not in have:
                        models.fetch(name, lambda share, words, name=name: self.told.emit(share, f"{name}: {words}"), self._stop)
                self.ended.emit(models.settings(chosen, self.agents.pc))
            except models.Stopped:
                pass
            except Exception as error:  # noqa: BLE001 - the user has to see what went wrong
                self.ended.emit(str(error))

        threading.Thread(target=work, daemon=True).start()

    def _ended(self, found) -> None:
        self._busy = False
        self.save.setEnabled(True)
        if isinstance(found, str):
            tint(self.news, "bad")
            self.news.setText(found)
            return
        from app.configuration.settings import save

        save(found)
        self.close()
        self._restart()

    def closeEvent(self, event) -> None:
        self._stop.set()
        event.accept()
