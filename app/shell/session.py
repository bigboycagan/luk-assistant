"""What Windows tells every window: the user locked or unlocked, a sound device came or went, the power changed."""
import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget

_SESSION, _DEVICES, _POWER = 0x02B1, 0x0219, 0x0218
_LOCK, _UNLOCK = 7, 8


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, handle):
        super().__init__()
        self._handle = handle

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message in (_SESSION, _DEVICES, _POWER):
                self._handle(msg.message, msg.wParam)
        return False, 0


class Session(QObject):
    """Windows calls these, so nothing has to be polled."""

    locked = Signal()
    unlocked = Signal()
    devices_changed = Signal()
    power_changed = Signal()

    def __init__(self):
        super().__init__()
        self._window = QWidget()  # never shown, it only receives messages
        ctypes.windll.wtsapi32.WTSRegisterSessionNotification(wintypes.HWND(int(self._window.winId())), 0)
        self._settle = QTimer(self, singleShot=True, interval=1500)  # one headset causes many messages
        self._settle.timeout.connect(self.devices_changed)
        self._filter = _Filter(self._on)
        QApplication.instance().installNativeEventFilter(self._filter)

    def _on(self, message: int, detail: int) -> None:
        if message == _DEVICES:
            self._settle.start()
        elif message == _POWER:
            self.power_changed.emit()
        elif detail == _LOCK:
            self.locked.emit()
        elif detail == _UNLOCK:
            self.unlocked.emit()

    def close(self) -> None:
        QApplication.instance().removeNativeEventFilter(self._filter)
        ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(wintypes.HWND(int(self._window.winId())))
