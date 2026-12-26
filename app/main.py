"""LUK: a background program with a tray icon. The panel is built when the user first opens it."""
import faulthandler
import logging
import logging.handlers
import os
import subprocess
import sys
import threading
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

        self._app, self._panel, self._leaving = app, None, False
        self.state, self.user, self.reply, self.question, self.problem, self.notice = "loading", "", "", None, "", ""
        self.service = Service(self.event.emit)
        self.event.connect(self._on_event)
        self.tray = Tray(self)
        self.session = Session()
        self.session.devices_changed.connect(self.service.devices_changed)
        self.session.locked.connect(self.close_panel)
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
        if not self._panel:
            from app.interface.panel import Panel

            self._panel = Panel(self)
        self._panel.open(page)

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
        if kind == "control":
            {"offline": self.quit, "restart": self.restart}[data]()
            return
        if kind == "setting":
            self.service.change(*data)
        elif kind == "state":
            self.state, self.problem = data, ""
        elif kind == "user":
            self.user, self.reply = data, ""
        elif kind == "luk":
            self.reply = data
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
        self.close_panel()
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
    log.info("LUK starts%s", " in the background" if background else "")
    shell = Shell(app, instance)
    shell.begin()
    if not background:
        shell.open_panel()
    app.exec()
    shell.quit()


if __name__ == "__main__":
    main()
