"""What Windows tells LUK: the user locked or unlocked, pressed the shortcut, a sound device came or went, the power changed."""
import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget

_SESSION, _DEVICES, _POWER = 0x02B1, 0x0219, 0x0218
_LOCK, _UNLOCK = 7, 8
_HOTKEY, _CTRL_SHIFT_ONCE, _SPACE = 0x0312, 0x4006, 0x20
# For Focus, the first one that no other program has: (as it is written, modifiers without repeat, key)
_FOCUS = (("Alt+Space", 0x4001, _SPACE), ("Ctrl+Alt+Space", 0x4003, _SPACE), ("Ctrl+Alt+F", 0x4003, ord("F")))


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, handle):
        super().__init__()
        self._handle = handle

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message in (_SESSION, _DEVICES, _POWER, _HOTKEY):
                self._handle(msg.message, msg.wParam)
                if msg.message == _HOTKEY:
                    return True, 0  # done, or Qt brings the same press a second time
        return False, 0


class Session(QObject):
    """Windows calls these, so nothing has to be polled."""

    locked = Signal()
    unlocked = Signal()
    devices_changed = Signal()
    power_changed = Signal()
    shortcut = Signal()  # Ctrl+Shift+Space, from any program
    focus = Signal()
    escape = Signal()  # only while Focus works

    def __init__(self):
        super().__init__()
        self._window = QWidget()  # never shown, it only receives messages
        ctypes.windll.wtsapi32.WTSRegisterSessionNotification(wintypes.HWND(int(self._window.winId())), 0)
        self._settle = QTimer(self, singleShot=True, interval=1500)  # one headset causes many messages
        self._settle.timeout.connect(self.devices_changed)
        self._filter = _Filter(self._on)
        QApplication.instance().installNativeEventFilter(self._filter)
        if not ctypes.windll.user32.RegisterHotKey(wintypes.HWND(int(self._window.winId())), 1, _CTRL_SHIFT_ONCE, _SPACE):
            logging.getLogger("luk").warning("another program already uses Ctrl+Shift+Space")
        self.focus_keys = next((name for name, held, key in _FOCUS if self._register(2, held, key)), "")
        logging.getLogger("luk").info("Focus opens with %s", self.focus_keys or "the tray menu only")

    def _register(self, number: int, held: int, key: int) -> bool:
        return bool(ctypes.windll.user32.RegisterHotKey(wintypes.HWND(int(self._window.winId())), number, held, key))

    def focus_held(self) -> bool:
        """Whether the shortcut of Focus is still down."""
        key = next((k for name, _, k in _FOCUS if name == self.focus_keys), 0)
        return bool(key and ctypes.windll.user32.GetAsyncKeyState(key) & 0x8000)

    @staticmethod
    def calm_menus() -> None:
        """Alt that goes up alone would open the menu of the window in front. A key that means nothing, pressed in between, keeps it shut."""
        for flags in (0, 2):
            ctypes.windll.user32.keybd_event(0xE8, 0, flags, 0)

    def catch_escape(self, on: bool) -> None:
        """While Focus works in other windows, Escape stops it from there."""
        self._register(3, 0x4000, 0x1B) if on else ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(int(self._window.winId())), 3)

    def _on(self, message: int, detail: int) -> None:
        if message == _DEVICES:
            self._settle.start()
        elif message == _POWER:
            self.power_changed.emit()
        elif message == _HOTKEY:
            {1: self.shortcut, 2: self.focus, 3: self.escape}[detail].emit()
        elif detail == _LOCK:
            self.locked.emit()
        elif detail == _UNLOCK:
            self.unlocked.emit()

    def close(self) -> None:
        for number in (1, 2, 3):
            ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(int(self._window.winId())), number)
        QApplication.instance().removeNativeEventFilter(self._filter)
        ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(wintypes.HWND(int(self._window.winId())))
