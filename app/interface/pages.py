"""The memory page and the settings page: plain rows with a hairline between them."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.interface import look
from app.interface.look import EDGE, GROUND, MUTED, TEXT, Icon, Switch, font
from app.shell import autostart

MENU = f"""QMenu {{ color: {TEXT}; background: {GROUND}; border: 1px solid {EDGE}; padding: 5px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 6px; }} QMenu::item:selected {{ background: #1B242C; }}"""


class Page(QScrollArea):
    def __init__(self, shell, w: dict[str, str]):
        super().__init__(widgetResizable=True)
        self.shell, self.w = shell, w
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(f"Page, MemoryPage, SettingsPage {{ background: {GROUND}; border-bottom-left-radius: 19px; border-bottom-right-radius: 19px; }}")
        self.fill()

    def fill(self) -> None:
        at = self.verticalScrollBar().value()
        content = QWidget()
        self.column = QVBoxLayout(content)
        self.column.setContentsMargins(24, 2, 20, 18)
        self.column.setSpacing(0)
        self.build()
        self.column.addStretch()
        self.setWidget(content)
        self.verticalScrollBar().setValue(at)

    def build(self) -> None:
        raise NotImplementedError

    def heading(self, text: str) -> None:
        label = QLabel(text)
        label.setFont(font(9.5, 600))
        label.setIndent(0)
        label.setStyleSheet(f"color: {MUTED}; padding-top: {16 if self.column.count() else 4}px; padding-bottom: 2px;")
        self.column.addWidget(label)

    def row(self, *widgets: QWidget, height: int = 42) -> None:
        line = QWidget()
        line.setMinimumHeight(height)
        line.setObjectName("row")
        line.setStyleSheet(f"#row {{ border-bottom: 1px solid {EDGE}; }}")
        across = QHBoxLayout(line)
        across.setContentsMargins(0, 4, 0, 4)
        across.setSpacing(8)
        across.addWidget(widgets[0], 1)
        for widget in widgets[1:]:
            across.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        self.column.addWidget(line)

    @staticmethod
    def label(text: str, size: float = 10.5, colour: str = TEXT) -> QLabel:
        label = QLabel(text, wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        label.setFont(font(size))
        label.setStyleSheet(f"color: {colour};")
        return label


class SettingsPage(Page):
    def build(self) -> None:
        w, s = self.w, self.shell.service.settings
        self.heading(w["activation"])
        self.switch("wake_word")
        self.switch("clap_activation")
        self.pick("clap_cooldown", [(n, w["seconds"].format(n)) for n in (2, 5, 10, 30)])
        self._voice()
        self.heading(w["greeting"])
        song = QPushButton(Path(s.greeting_song).stem[:18] if s.greeting_song else w["none"])
        song.setFont(font(10))
        song.setToolTip(s.greeting_song or "")
        song.clicked.connect(lambda: self._song(song))
        self.row(self.label(w["greeting_song"]), song)
        self.pick("entrance_minutes", [(0, w["every_time"]), *((60 * h, w["hour"].format(h)) for h in (1, 3, 8))])
        self.switch("briefing")
        self.heading(w["behaviour"])
        self.row(self.label(w["start_with_windows"]), self._autostart())
        self.switch("welcome")
        self.pick("away_minutes", [(n, w["minutes"].format(n)) for n in (10, 30, 60, 120)])
        self.switch("warnings")
        self.switch("learn")

    def switch(self, name: str) -> None:
        button = Switch(getattr(self.shell.service.settings, name), self.w[name])
        button.toggled.connect(lambda on: self._change(name, on))
        self.row(self.label(self.w[name]), button)

    def pick(self, name: str, choices: list[tuple[float, str]]) -> None:
        now = getattr(self.shell.service.settings, name)
        button = QPushButton(dict(choices).get(now, f"{now:g}"))
        button.setFont(font(10))

        def choose() -> None:
            menu = self._menu(button)
            for value, label in choices:
                menu.addAction(label, lambda v=value, t=label: (self._change(name, v), button.setText(t)))
            menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

        button.clicked.connect(choose)
        self.row(self.label(self.w[name]), button)

    def _voice(self) -> None:
        engine, w = self.shell.service.engine, self.w
        known = bool(engine and engine.owner.known)
        button = QPushButton(w["voice_known"] if known else w["teach"])
        button.setFont(font(10))
        button.setEnabled(bool(engine) and not self.shell.service.loading)

        def learn() -> None:
            self.shell.open_panel("talk")  # the sentences to repeat are shown there
            engine.start_lesson()

        def choose() -> None:
            menu = self._menu(button)
            menu.addAction(w["teach_again"], learn)
            menu.addAction(w["forget_voice"], lambda: (engine.owner.forget(), self.fill()))
            menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

        button.clicked.connect(choose if known else learn)
        self.row(self.label(w["my_voice"]), button)
        if known:  # before that there is nobody to obey alone
            self.switch("only_me")

    def _autostart(self) -> Switch:
        button = Switch(autostart.enabled(), self.w["start_with_windows"])
        button.toggled.connect(lambda on: (autostart.set_enabled(on), self._change("start_with_windows", on)))
        return button

    def _change(self, name: str, value) -> None:
        self.shell.service.change(name, value)
        self.shell.tray.refresh()

    @staticmethod
    def _menu(parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        menu.setFont(font(10))
        menu.setStyleSheet(MENU)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        return menu

    def _song(self, button: QPushButton) -> None:
        def choose() -> None:
            path, _ = QFileDialog.getOpenFileName(self, self.w["greeting_song"], str(Path.home() / "Music"),
                                                  "Music (*.mp3 *.flac *.wav *.m4a *.ogg *.opus *.aac *.wma)")
            if path:
                self._change("greeting_song", path)
                self.fill()

        menu = self._menu(button)
        menu.addAction(self.w["choose"], choose)
        if self.shell.service.settings.greeting_song:
            menu.addAction(self.w["remove"], lambda: (self._change("greeting_song", None), self.fill()))
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))


class MemoryPage(Page):
    def build(self) -> None:
        w, memory = self.w, self.shell.service.memory
        if not memory:
            self.column.addWidget(self.label(w["loading"], colour=MUTED))
            return
        name, address = self._field(memory.name, ""), self._field(memory.address, w["address_hint"])
        for field in (name, address):
            field.editingFinished.connect(lambda: memory.set_name(name.text(), address.text()))
        self.row(self.label(w["your_name"]), name)
        self.row(self.label(w["address"]), address)
        self.heading(w["facts"])
        for item in reversed(memory.items):
            self._entry(item, w[item["kind"]])
        if not memory.items:
            self.column.addWidget(self.label(w["no_facts"], 10, MUTED))
        self.heading(w["talks"])
        for talk in reversed(memory.talks):
            self._entry(talk, talk["at"][:16].replace("T", " "))
        if not memory.talks:
            self.column.addWidget(self.label(w["no_talks"], 10, MUTED))
        self.column.addSpacing(16)
        self.column.addWidget(self.label(w["local"], 9, MUTED))

    @staticmethod
    def _field(text: str, hint: str) -> QLineEdit:
        field = QLineEdit(text, placeholderText=hint)
        field.setFont(font(10.5))
        field.setFixedWidth(170)
        return field

    def _entry(self, entry: dict, note: str) -> None:
        """One memory. A click on the text edits it."""
        box = QWidget()
        lines = QVBoxLayout(box)
        lines.setContentsMargins(0, 5, 0, 5)
        lines.setSpacing(1)
        text = self.label(entry["text"])
        text.setCursor(Qt.CursorShape.IBeamCursor)
        lines.addWidget(text)
        lines.addWidget(self.label(note, 9, MUTED))

        def edit(_event) -> None:
            field = QLineEdit(entry["text"])
            field.setFont(font(10.5))
            lines.replaceWidget(text, field)
            text.hide()
            field.setFocus()
            field.editingFinished.connect(lambda: (self.shell.service.memory.edit(entry, field.text()), self.fill()))

        text.mousePressEvent = edit
        delete = Icon(look.BIN, self.w["delete"], 30, 10)
        delete.clicked.connect(lambda: (self.shell.service.memory.delete(entry), self.fill()))
        self.row(box, delete)
