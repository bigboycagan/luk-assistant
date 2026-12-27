"""The memory page and the settings page: plain rows with a hairline between them."""
import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.interface import look
from app.interface.look import EDGE, GROUND, OVER, TEXT, Icon, Switch, font
from app.interface.parts import Line, Tabs, say
from app.shell import autostart

MENU = f"""QMenu {{ color: {TEXT}; background: {GROUND}; border: 1px solid {EDGE}; padding: 5px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 6px; }} QMenu::item:selected {{ background: {OVER}; }}"""


class Page(QScrollArea):
    def __init__(self, shell, w: dict[str, str]):
        super().__init__(widgetResizable=True)
        self.shell, self.w = shell, w
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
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
        label.setProperty("tone", "muted")
        label.setContentsMargins(0, 16 if self.column.count() else 4, 0, 2)
        self.column.addWidget(label)

    def row(self, *widgets: QWidget, height: int = 42) -> None:
        line = QWidget()
        line.setMinimumHeight(height)
        line.setObjectName("row")
        across = QHBoxLayout(line)
        across.setContentsMargins(0, 4, 0, 4)
        across.setSpacing(8)
        across.addWidget(widgets[0], 1)
        for widget in widgets[1:]:
            across.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        self.column.addWidget(line)

    @staticmethod
    def label(text: str, size: float = 10.5, muted: bool = False) -> QLabel:
        label = QLabel(text, wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        label.setFont(font(size))
        label.setProperty("tone", "muted" if muted else "")
        return label


class SettingsPage(Page):
    def build(self) -> None:
        w, s = self.w, self.shell.service.settings
        self.heading(w["activation"])
        self.switch("wake_word")
        self.switch("clap_activation")
        self.pick("clap_cooldown", [(0, w["none"]), (0.8, w["seconds"].format(0.8)), *((n, w["seconds"].format(n)) for n in (2, 5, 10))])
        self._claps()
        self._voice()
        self.heading(w["greeting"])
        song = QPushButton(Path(s.greeting_song).stem[:18] if s.greeting_song else "Spotify" if s.spotify_song else w["none"])
        if s.entrance_songs:
            song.setText(w["songs"].format(len(s.entrance_songs)))
        song.setFont(font(10))
        song.setToolTip("\n".join([e.get("title") or e["link"] for e in s.entrance_songs] or filter(None, (s.spotify_song, s.greeting_song))))
        song.clicked.connect(lambda: self._song(song))
        self.row(self.label(w["greeting_song"]), song)
        self.switch("clap_song")
        self.pick("entrance_minutes", [(0, w["every_time"]), *((60 * h, w["hour"].format(h)) for h in (1, 3, 8))])
        self.switch("briefing")
        self._favourites()
        self.heading(w["models"])
        change = QPushButton(w["models_open"])
        change.setFont(font(10))
        change.clicked.connect(self.shell.open_models)
        self.row(self.label(w["models_about"]), change)
        self.heading(w["behaviour"])
        self.row(self.label(w["start_with_windows"]), self._autostart())
        self._speaker()
        self.switch("welcome")
        self.pick("away_minutes", [(n, w["minutes"].format(n)) for n in (10, 30, 60, 120)])
        self.switch("warnings")
        self.switch("learn")
        self.switch("habits")
        self.switch("teasing")

    def _favourites(self) -> None:
        """One row for each shortcut, and an empty one for the next."""
        w, links = self.w, self.shell.service.settings.favourites
        self.heading(w["favourites"])
        self.column.addWidget(self.label(w["fav_hint"], 9.5, True))
        for name, link in [*links.items(), ("", "")]:
            title, address = QLineEdit(name, placeholderText=w["fav_name"]), QLineEdit(link, placeholderText=w["fav_link"])
            for field, wide in ((title, 150), (address, 190)):
                field.setFont(font(10))
                field.setFixedWidth(wide)
                field.setCursorPosition(0)

            def keep(old=name, title=title, address=address) -> None:
                new, link = title.text().strip(), address.text().strip()
                if new and not link or link and not new or (new, link) == (old, links.get(old, "")):
                    return  # half a shortcut, or nothing new
                kept = {(new if k == old else k): (link if k == old else v) for k, v in links.items()}
                if new and new not in kept:
                    kept[new] = link
                kept.pop("", None)
                self._change("favourites", kept)
                QTimer.singleShot(0, self.fill)  # not while the field is still busy with its own event

            title.editingFinished.connect(keep)
            address.editingFinished.connect(keep)
            self.row(title, address)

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

    def _speaker(self) -> None:
        """LUK's voice."""
        service, w = self.shell.service, self.w
        names = (("peter", w["voice_peter"]), ("kokoro", w["voice_kokoro"]))
        button = QPushButton(dict(names).get(service.settings.english_voice, names[0][1]))
        button.setFont(font(10))
        button.setEnabled(not service.loading)

        def choose() -> None:
            menu = self._menu(button)
            for name, label in names:
                menu.addAction(label, lambda n=name, t=label: (service.set_voice(n), button.setText(t)))
            menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

        button.clicked.connect(choose)
        self.row(self.label(w["luk_voice"]), button)

    def _claps(self) -> None:
        engine, w = self.shell.service.engine, self.w
        known = bool(engine and engine.own_claps.known)
        button = QPushButton(w["claps_known"] if known else w["teach"])
        button.setFont(font(10))
        button.setEnabled(bool(engine) and not self.shell.service.loading)

        def choose() -> None:
            menu = self._menu(button)
            menu.addAction(w["teach_again"], engine.learn_claps)
            menu.addAction(w["forget_voice"], lambda: (engine.own_claps.forget(), self.fill()))
            menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

        button.clicked.connect(choose if known else engine.learn_claps if engine else lambda: None)
        self.row(self.label(w["my_claps"]), button)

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
        self.switch("focus_shows_first")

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
        settings, copied = self.shell.service.settings, QApplication.clipboard().text().strip()
        menu.addAction(self.w["choose"], choose)
        link = re.fullmatch(r"(https://open\.spotify\.com/(?:intl-\w+/)?track/\w{22})(?:\?\S*)?|(spotify:track:\w{22})", copied)
        menu.addAction(self.w["from_spotify"], lambda: (self._change("spotify_song", link[1] or link[2]), self.fill())).setEnabled(bool(link))
        for entry in settings.entrance_songs:
            left = [e for e in settings.entrance_songs if e is not entry]
            menu.addAction(self.w["remove_one"].format(entry.get("title") or entry["link"][-22:]), lambda left=left: (self._change("entrance_songs", left), self.fill()))
        if settings.greeting_song or settings.spotify_song:
            menu.addAction(self.w["remove"], lambda: (self._change("greeting_song", None), self._change("spotify_song", ""), self.fill()))
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))


class InstructionsPage(Page):
    """What the user has told LUK and Mark to keep to, and on the other side the skills that Mark can draw on."""

    _side = 0  # the side that was open last

    def build(self) -> None:
        self.column.setContentsMargins(20, 2, 16, 18)
        tabs = Tabs([self.w["rules"], self.w["skills"]], self._side)
        tabs.chosen.connect(self._turn)
        self.column.addWidget(tabs)
        self._skills() if self._side else self._rules()

    def _turn(self, side: int) -> None:
        InstructionsPage._side = side
        QTimer.singleShot(260 if look.animations_on() else 0, self.fill)  # when the slide has arrived

    def _title(self, text: str, about: str, above: int = 20) -> None:
        for widget, top, below in ((say(text, 12, weight=600, display=True), above, 1), (say(about, 9.5, "muted"), 0, 9)):
            widget.setContentsMargins(4, top, 4, below)
            self.column.addWidget(widget)

    def _rules(self) -> None:
        w, service = self.w, self.shell.service
        self._title(w["rules_general"], w["rules_general_hint"])
        self.column.addWidget(self._box(service.settings.instructions, w["rules_placeholder"], lambda t: service.change("instructions", t)))
        desk = service.desk
        if desk and desk.place:
            self._title(desk.place.name, w["rules_project_hint"].format(desk.place.name), 24)
            self.column.addWidget(self._box(desk.project_rules(), w["rules_placeholder"], desk.set_project_rules))
        else:
            self._title(w["rules_project"], w["rules_no_project"], 24)

    def _skills(self) -> None:
        w, desk = self.w, self.shell.service.desk
        about = say(w["skills_hint"] if desk else w["loading"], 9.5, "muted")
        about.setContentsMargins(4, 14, 4, 0)
        self.column.addWidget(about)
        if not desk:
            return
        every = desk.skills.all()
        craft = [s for s in every if s.builtin and s.name in ("Debugging", "Writing Skills")]
        for title, group in ((w["skills_yours"], [s for s in every if not s.builtin]), (w["skills_design"], [s for s in every if s.builtin and s not in craft]), (w["skills_craft"], craft)):
            if group:
                head = say(title, 12, weight=600, display=True)
                head.setContentsMargins(4, 18, 4, 7)
                self.column.addWidget(head)
                self.column.addWidget(self._shelf(desk.skills, group))

    def _shelf(self, skills, group: list) -> QFrame:
        """Skills of one kind on one surface, each with a line that says what it is good for."""
        w, shelf = self.w, QFrame()
        shelf.setObjectName("card")
        column = QVBoxLayout(shelf)
        column.setContentsMargins(16, 3, 12, 3)
        column.setSpacing(0)
        for i, skill in enumerate(group):
            row = QWidget()
            row.setObjectName("row" if i < len(group) - 1 else "")
            across, words = QHBoxLayout(row), QVBoxLayout()
            across.setContentsMargins(0, 9, 0, 9)
            across.setSpacing(4)
            words.setSpacing(1)
            words.addWidget(say(re.sub(r" \(.*\)$", "", skill.name), 10.5, weight=600))
            line = Line(9.5, muted=True)
            line.setText(w["skill_lines"].get(skill.name, skill.when) if skill.builtin else f"{skill.when} \u00b7 {w['skills_custom'].format(skill.version)}")
            line.setToolTip(skill.when)
            words.addWidget(line)
            across.addLayout(words, 1)
            if not skill.builtin:
                if skill.version > 1:
                    across.addWidget(self._act(look.UNDO, w["skills_rollback"], lambda n=skill.name: skills.rollback(n)))
                across.addWidget(self._act(look.BIN, w["delete"], lambda n=skill.name: skills.delete(n)))
            switch = Switch(skill.enabled, skill.name)
            switch.toggled.connect(lambda on, n=skill.name: skills.set_enabled(n, on))
            across.addSpacing(8)
            across.addWidget(switch)
            column.addWidget(row)
        return shelf

    def _act(self, glyph: str, name: str, act) -> Icon:
        icon = Icon(glyph, name, 30, 10)
        icon.clicked.connect(lambda: (act(), QTimer.singleShot(0, self.fill)))
        return icon

    @staticmethod
    def _box(text: str, hint: str, store) -> QPlainTextEdit:
        box = QPlainTextEdit(text)
        box.setPlaceholderText(hint)
        box.setFont(font(10.5))
        box.setFixedHeight(96)
        box.setFrameShape(QFrame.Shape.NoFrame)
        later = QTimer(box, interval=150, singleShot=True)  # save a short moment after they stop typing
        later.timeout.connect(lambda: store(box.toPlainText().strip()))
        box.textChanged.connect(later.start)
        return box


class MemoryPage(Page):
    def build(self) -> None:
        w, memory = self.w, self.shell.service.memory
        if not memory:
            self.column.addWidget(self.label(w["loading"], muted=True))
            return
        name, address = self._field(memory.name, ""), self._field(memory.address, w["address_hint"])
        note = self.label(w["not_that_name"], 10, True)
        note.hide()

        def keep() -> None:
            refused = not memory.set_name(name.text(), address.text())
            if refused:
                name.setText(memory.name)
                address.setText(memory.address)
                note.show()
            elif address.isModified() or name.isModified():
                note.hide()

        for field in (name, address):
            field.editingFinished.connect(keep)
        self.row(self.label(w["your_name"]), name)
        self.row(self.label(w["address"]), address)
        self.column.addWidget(note)
        self.heading(w["facts"])
        for item in reversed(memory.items):
            self._entry(item, w[item["kind"]])
        if not memory.items:
            self.column.addWidget(self.label(w["no_facts"], 10, True))
        engine = self.shell.service.engine
        personal, modes = getattr(engine, "personal", None), engine.tools.modes if engine else None
        if personal and personal.habits:
            self.heading(w["usual"])
            for habit in personal.habits:
                self._fixed(habit["what"], w["usually"].format(habit["time"], habit["days"]), lambda h=habit: personal.forget_habit(h["what"]))
        if modes and modes.names:
            self.heading(w["protocols"])
            for name in modes.names:
                self._fixed(name.capitalize(), ", ".join(modes.steps(name)), lambda n=name: modes.delete(n))
        self.heading(w["talks"])
        for talk in reversed(memory.talks):
            self._entry(talk, talk["at"][:16].replace("T", " "))
        if not memory.talks:
            self.column.addWidget(self.label(w["no_talks"], 10, True))
        self.column.addSpacing(16)
        self.column.addWidget(self.label(w["local"], 9, True))

    @staticmethod
    def _field(text: str, hint: str) -> QLineEdit:
        field = QLineEdit(text, placeholderText=hint)
        field.setFont(font(10.5))
        field.setFixedWidth(170)
        return field

    def _fixed(self, text: str, note: str, remove) -> None:
        """Something to read and delete."""
        box = QWidget()
        lines = QVBoxLayout(box)
        lines.setContentsMargins(0, 5, 0, 5)
        lines.setSpacing(1)
        lines.addWidget(self.label(text))
        lines.addWidget(self.label(note, 9, True))
        delete = Icon(look.BIN, self.w["delete"], 30, 10)
        delete.clicked.connect(lambda: (remove(), self.fill()))
        self.row(box, delete)

    def _entry(self, entry: dict, note: str) -> None:
        """One memory. A click on the text edits it."""
        box = QWidget()
        lines = QVBoxLayout(box)
        lines.setContentsMargins(0, 5, 0, 5)
        lines.setSpacing(1)
        text = self.label(entry["text"])
        text.setCursor(Qt.CursorShape.IBeamCursor)
        lines.addWidget(text)
        lines.addWidget(self.label(note, 9, True))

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
