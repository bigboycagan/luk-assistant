"""LUK: a background program with a tray icon and a small orb on the screen, which opens into the bar."""
import faulthandler
import logging
import logging.handlers
import os
import subprocess
import sys
import threading
import time
import warnings

warnings.filterwarnings("ignore")
if os.environ.get("LUK_ONLINE") != "1":  # before any import of huggingface_hub, which reads it only once
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

from PySide6.QtCore import QObject, QTimer, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.assistant.service import Service  # noqa: E402
from app.configuration.settings import ROOT  # noqa: E402
from app.shell import autostart  # noqa: E402
from app.shell.instance import NAME, Instance  # noqa: E402

log = logging.getLogger("luk")


class Shell(QObject):
    """Connects the service, the tray icon and the panel. Lives on the interface thread."""

    event = Signal(str, object)  # carries the service's events over from its threads

    def __init__(self, app: QApplication, instance: Instance):
        super().__init__()
        from app.shell.session import Session
        from app.shell.tray import Tray

        self._app, self._panel, self._focus, self._leaving = app, None, None, False
        self.state, self.user, self.reply, self.question, self.problem, self.notice = "loading", "", "", None, "", ""
        self.told = 0.0  # when the last reply came
        self.service = Service(self.event.emit)
        self.event.connect(self._on_event)
        self.tray = Tray(self)
        self.session = Session()
        self.session.devices_changed.connect(self.service.devices_changed)
        self.session.locked.connect(self.close_panel)
        self.session.shortcut.connect(self.toggle_panel)
        self.session.focus.connect(self.focus_key)
        self._ring = self._marks = None
        self._held = QTimer(self, interval=15)  # only while the shortcut of Focus is down
        self._held.timeout.connect(self._watch_key)
        self._pressed = 0.0
        self.session.escape.connect(lambda: self._focus and self._focus.escape())
        instance.asked.connect(self._asked)
        self._pulse = QTimer(self, interval=15000)  # notices a sound device that died silently
        self._pulse.timeout.connect(self.service.check_devices)
        self._pulse.start()
        app.commitDataRequest.connect(lambda _manager: self.service.close())  # Windows is signing out

    def begin(self) -> None:
        self.service.start()
        try:
            if autostart.enabled() != self.service.settings.start_with_windows:
                autostart.set_enabled(self.service.settings.start_with_windows)
        except OSError:
            log.exception("could not change the Windows startup entry")

    # Panel

    def open_panel(self, page: str = "talk") -> None:
        self.show_orb()
        self._panel.open(page)

    def show_orb(self) -> None:
        if not self._panel:
            from app.interface.panel import Panel

            self._panel = Panel(self)
            self._panel.rest()

    # Focus

    def make_focus(self) -> None:
        """Ahead of time, so that Focus only has to appear."""
        from app.interface.focus_bar import FocusBar

        self._focus = FocusBar(self)
        self._focus.stay.connect(self.session.catch_escape)

    @property
    def keys(self) -> str:
        return self.session.focus_keys or "Esc"

    def focus_key(self) -> None:
        """Pressed once, Focus listens until the next press. Held down, it listens until the key is let go. Pressed twice quickly, it is a bar to type into."""
        if not self._focus:
            self.make_focus()
        now, before = time.monotonic(), self._pressed
        self._pressed = now
        self.session.calm_menus()
        if self._focus.voice and self._focus.is_open:
            self.type_focus() if now - before < 0.45 else self._focus.dismiss()
            return
        if self._focus.is_open and self._focus.isActiveWindow():
            self._focus.dismiss()
            return
        self.open_focus()
        if self.service.ear.on:
            self._held.start()

    def _watch_key(self) -> None:
        ear, down = self.service.ear, self.session.focus_held()
        if not ear.on:
            self._held.stop()
        elif not down:
            self._held.stop()
            if ear.held:
                ear.let_go()
        elif not ear.held and time.monotonic() - self._pressed > 0.35:
            ear.hold()

    def type_focus(self, note: str = "") -> None:
        if not self._focus:
            self.make_focus()
        self._focus.open(self._from(), note)

    def _from(self) -> str:
        """Whose icon turns into the cloud. The window of that one goes."""
        came = "luk"
        if self._panel and self._panel.is_open:
            came = "mark" if self._panel.page == "coworker" and self.service.desk and self.service.desk.on else "luk"
            self._panel.dismiss()
        return came

    def open_focus(self) -> None:
        """Listen. Without a microphone, let the user type."""
        if not self._focus:
            self.make_focus()
        came = self._from()
        if not self._focus.listen(came):
            from app.interface.words import words

            self._focus.open(came, words(self.service.settings.language)["f_deaf"])

    def leave_focus(self, to: str) -> None:
        """From Focus to LUK, to Mark or to a page of LUK. The cloud becomes the icon of the one who takes over."""
        self._focus.dismiss()
        if self.service.focus.holds and to != "mark":  # LUK's model comes back at once, and the icon shows how far it is
            threading.Thread(target=self.service.focus.leave, name="focus leaves", daemon=True).start()
        self.show_orb()
        self._panel.arrive({"luk": "talk", "mark": "coworker"}.get(to, to))

    def toggle_panel(self) -> None:
        self.close_panel() if self._panel and self._panel.is_open else self.open_panel()

    def close_panel(self) -> None:
        if self._panel:
            self._panel.dismiss()

    def _asked(self, wish: str) -> None:
        if wish == "open":
            self.open_panel()
        elif wish == "quit":
            self.quit()

    # Events

    def _on_event(self, kind: str, data) -> None:
        if kind == "focus":
            if self._focus:
                self._focus.refresh()
            return
        if kind == "pointed":  # Focus clicks there
            if self.service.ear.on or self._focus and self._focus.is_open:
                from app.interface.ring import Ring

                self._ring = self._ring or Ring()
                self._ring.point(*data)
            return
        if kind == "mark":  # Focus draws on the screen, or clears it
            if data or self._marks:
                from app.interface.marks import Marks

                self._marks = self._marks or Marks()
                self._marks.put(data)
            return
        if kind == "control":
            if data == "focus":
                self.open_focus()
                return
            {"offline": self.quit, "restart": self.restart}[data]()
            return
        if kind == "coworker":  # often, while the large model writes
            if self._panel:
                self._panel.refresh(kind)
            return
        if kind == "setting":
            self.service.change(*data)
        elif kind == "state":
            self.state, self.problem = data, ""
        elif kind == "user":
            self.user, self.reply = data, ""
        elif kind == "luk":
            self.reply, self.told = data, time.monotonic()
        elif kind == "confirm":
            self.question = data
        elif kind == "error":
            self.problem = str(data)
        elif kind == "notice":
            self.notice = data
        self.tray.refresh()
        if self._panel:
            self._panel.refresh(kind)

    def set_listening(self, on: bool) -> None:
        self.service.set_listening(on)
        self.tray.refresh()
        if self._panel:
            self._panel.refresh("mic")

    # The end

    def quit(self, restart: bool = False) -> None:
        if self._leaving:
            return
        self._leaving = True
        log.info("restarting" if restart else "going offline")
        if self._panel:
            self._panel.vanish()
        self.tray.hide()
        self.session.close()

        def leave() -> None:
            self.service.close(keep_mind=restart)
            done.set()

        done = threading.Event()
        threading.Thread(target=leave, name="close", daemon=True).start()
        done.wait(8)  # a hanging driver must not keep LUK alive
        if restart:
            subprocess.Popen([autostart.quiet_python(), str(ROOT / "app" / "luk.pyw"), "--background", "--restarted"], cwd=ROOT,
                             creationflags=subprocess.DETACHED_PROCESS, close_fds=True)
        logging.shutdown()
        os._exit(0)  # the models leave threads behind that would keep Python waiting

    def open_models(self) -> None:
        """The choice of the language models, in a window of its own."""
        from app.interface.models import ModelsWindow

        try:
            self._models.raise_()
        except (AttributeError, RuntimeError):  # never opened, or closed again
            self._models = ModelsWindow(self.service, self.restart)
        self._models.show()
        self._models.activateWindow()

    def restart(self) -> None:
        self.quit(restart=True)


def _write_log() -> None:
    """There is no console, so everything goes to files. LUK's own log keeps the last 3 MB."""
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = sys.stderr = open(ROOT / "luk-output.log", "w", encoding="utf-8", buffering=1)
    faulthandler.enable(sys.stderr)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.handlers.RotatingFileHandler(ROOT / "luk.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")])
    for noisy in ("httpx", "faster_whisper", "huggingface_hub", "phonemizer", "comtypes"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    sys.excepthook = lambda *error: log.error("unexpected error", exc_info=error)
    threading.excepthook = lambda error: log.error("unexpected error in %s", error.thread, exc_info=(error.exc_type, error.exc_value, error.exc_traceback))


def main() -> None:
    background, restarted = "--background" in sys.argv, "--restarted" in sys.argv
    app = QApplication(sys.argv[:1])
    app.setApplicationName("LUK")
    app.setQuitOnLastWindowClosed(False)
    instance = Instance(os.environ.get("LUK_INSTANCE", NAME))
    if not instance.claim(wait=15 if restarted else 0):
        instance.tell("quit" if "--quit" in sys.argv else "background" if background else "open")
        return
    if "--quit" in sys.argv:
        return
    _write_log()
    sys.setswitchinterval(0.001)  # Python threads take turns more often, so that a busy one does not hold up the animation
    log.info("LUK starts%s", " in the background" if background else "")
    shell = Shell(app, instance)
    shell.begin()
    QTimer.singleShot(1500, lambda: shell._focus or shell.make_focus())  # after LUK itself is on the screen
    shell.show_orb() if background or restarted else shell.open_panel()
    app.exec()
    shell.quit()


if __name__ == "__main__":
    main()
