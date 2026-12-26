"""One LUK at a time. A second start only tells the first one to show itself."""
import ctypes
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

NAME = "luk-assistant"
_ALREADY_EXISTS = 183


class Instance(QObject):
    asked = Signal(str)  # what a second start wants: "open", "quit" or "background"

    def __init__(self, name: str = NAME):
        super().__init__()
        self._name, self._mutex, self._server = name, None, None

    def claim(self, wait: float = 0.0) -> bool:
        """True if this is the only LUK. wait gives an old one, which is just closing, time to leave."""
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        deadline = time.monotonic() + wait
        while True:
            mutex = kernel.CreateMutexW(None, False, f"Local\\{self._name}")
            if ctypes.get_last_error() != _ALREADY_EXISTS:
                self._mutex = mutex  # Windows frees it when the process ends, even after a crash
                break
            kernel.CloseHandle(ctypes.c_void_p(mutex))
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.2)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._read)
        self._server.listen(self._name)
        return True

    def tell(self, message: str) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self._name)
        if not socket.waitForConnected(1000):
            return False
        socket.write(message.encode())
        socket.waitForBytesWritten(1000)
        socket.disconnectFromServer()
        return True

    def _read(self) -> None:
        while socket := self._server.nextPendingConnection():
            if socket.bytesAvailable() or socket.waitForReadyRead(500):
                self.asked.emit(bytes(socket.readAll()).decode("utf-8", "replace"))
            socket.deleteLater()
