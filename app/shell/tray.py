"""The tray icon: LUK's menu, and the way to the bar without a voice."""
import ctypes

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QCursor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from app.interface import orb
from app.interface.look import EDGE, GROUND, ICE, MUTED, OVER, TEXT, font
from app.interface.words import words

MENU = f"""
QMenu {{ color: {TEXT}; background: {GROUND}; border: 1px solid {EDGE}; padding: 6px; }}
QMenu::item {{ padding: 7px 28px 7px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {OVER}; }}
QMenu::item:disabled {{ color: {MUTED}; }}
QMenu::separator {{ height: 1px; background: {EDGE}; margin: 6px 10px; }}
QMenu::indicator {{ width: 6px; height: 6px; margin-left: 8px; border-radius: 3px; }}
QMenu::indicator:checked {{ background: {ICE}; }}
"""


def icon(state: str) -> QIcon:
    """LUK's orb. Blue while it listens, grey while it does not."""
    result = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 256):
        image = QPixmap(size, size)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setOpacity(0.6 if state == "loading" else 1.0)
        orb.paint(painter, QPointF(size / 2, size / 2), size * 0.44, orb.OFF if state == "off" else orb.AWAKE, depth=0.24)
        painter.end()
        result.addPixmap(image)
    return result


class Tray(QSystemTrayIcon):
    def __init__(self, shell):
        super().__init__()
        self._shell, self._shown = shell, ""
        self._icons = {state: icon(state) for state in ("on", "off", "loading")}
        QApplication.instance().setWindowIcon(self._icons["on"])
        self._menu = QMenu()
        self._menu.setFont(font(10))
        self._menu.setStyleSheet(MENU)
        self._menu.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self._menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self._menu.aboutToShow.connect(self._fill)
        self._fill()
        self.setContextMenu(self._menu)
        # A double click also begins with a single one, so the menu waits until it is clear which it is
        self._single = QTimer(self, singleShot=True, interval=min(300, QApplication.doubleClickInterval()))
        self._single.timeout.connect(self.popup)
        self.activated.connect(self._clicked)
        self.refresh()
        self.show()

    def _clicked(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._single.stop()
            self._shell.open_panel()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._single.start()

    def popup(self) -> None:
        # Windows closes a tray menu on a click elsewhere only if its program is in front
        ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(int(self._menu.winId())))
        self._menu.popup(QCursor.pos())

    def _status(self) -> tuple[str, str]:
        """(icon, line for the tooltip)"""
        service, w = self._shell.service, words("en")
        if not service.listening:
            return "off", w["off"]
        if service.mic_problem:
            return "off", w["no_mic"]
        if "ears" in service.loading:
            return "loading", w["loading"]
        if service.loading:
            return "on", w["still"].format(", ".join(w["hearing_part" if p == "hearing" else p] for p in service.loading))
        state = self._shell.state
        return "on", w["error"] if self._shell.problem else w["listening"] if state in ("asleep", "listening") else w.get(state, "")

    def refresh(self) -> None:
        kind, line = self._status()
        if kind != self._shown:
            self._shown = kind
            self.setIcon(self._icons[kind])
        self.setToolTip(f"LUK\n{line}")

    def _fill(self) -> None:
        shell, menu = self._shell, self._menu
        service, w = shell.service, words("en")
        menu.clear()
        first = menu.addAction(w["open"] + "\tCtrl+Shift+Space", shell.open_panel)
        first.setFont(font(10, 600))
        keys = getattr(shell.session, "focus_keys", "") if getattr(shell, "session", None) else ""
        menu.addAction(w["f_open"] + (f"\t{keys}" if keys else ""), shell.open_focus)
        menu.addAction(w["f_type"], shell.type_focus)
        menu.addSeparator()
        listening = menu.addAction(w["listen_on" if service.listening else "listen_off"], lambda: shell.set_listening(not service.listening))
        listening.setEnabled("ears" not in service.loading)
        name = service.mic_problem and w["no_mic"] or (service.mic.name if service.mic and service.mic.active else w["mic_free"])
        menu.addAction(w["mic"].format(name[:36])).setEnabled(False)
        menu.addSeparator()
        menu.addAction(w["memory"], lambda: shell.open_panel("memory"))
        menu.addAction(w["settings"], lambda: shell.open_panel("settings"))
        menu.addSeparator()
        menu.addAction(w["restart"], shell.restart)
        menu.addAction(w["exit"], shell.quit)
