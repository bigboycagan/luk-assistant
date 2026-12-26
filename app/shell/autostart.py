"""Start LUK when the user signs in to Windows: one value under the user's own Run key, no administrator rights."""
import sys
import winreg
from pathlib import Path

from app.configuration.settings import ROOT

KEY, VALUE = r"Software\Microsoft\Windows\CurrentVersion\Run", "LUK"
_APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def quiet_python() -> str:
    """pythonw.exe is a Windows program without a console, so no black window can appear."""
    return str(Path(sys.executable).with_name("pythonw.exe"))


def command() -> str:
    return f'"{quiet_python()}" "{ROOT / "app" / "luk.pyw"}" --background'


def _read(path: str, name: str):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def enabled() -> bool:
    if _read(KEY, VALUE) != command():
        return False
    approved = _read(_APPROVED, VALUE)  # Task Manager writes an odd first byte when the user turns an entry off there
    return not (approved and approved[0] % 2)


def set_enabled(on: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        if on:
            winreg.SetValueEx(key, VALUE, 0, winreg.REG_SZ, command())
            return
        try:
            winreg.DeleteValue(key, VALUE)
        except FileNotFoundError:
            pass
