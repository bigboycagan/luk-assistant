"""Find and start installed applications."""
import difflib
import json
import logging
import os
import re
import subprocess
import threading
import winreg

from app.memory.store import Store
from app.tools.base import ToolError

# Spoken English names for apps that Windows lists under a longer name.
# Each value is part of the app's id, or its full listed name.
ALIASES = {
    "cmd": "cmd.exe", "command prompt": "cmd.exe", "calculator": "windowscalculator", "notepad": "windowsnotepad",
    "file explorer": "microsoft.windows.explorer", "explorer": "microsoft.windows.explorer",
    "settings": "immersivecontrolpanel", "control panel": "microsoft.windows.controlpanel", "camera": "windowscamera",
    "photos": "microsoft.onedrive.photos", "clock": "windowsalarms", "weather": "bingweather", "store": "windowsstore",
    "snipping tool": "screensketch", "sticky notes": "stickynotes", "sound recorder": "soundrecorder",
    "media player": "zunemusic", "system information": "msinfo32.exe", "registry editor": "regedit.exe",
    "services": "services.msc", "disk cleanup": "cleanmgr.exe", "magnifier": "magnify.exe", "chrome": "google chrome",
    "edge": "microsoft edge", "vs code": "visual studio code", "vscode": "visual studio code",
    "powershell": "v1.0\\powershell.exe", "zen browser": "zen",
}
EXECUTABLES = {"task manager": "taskmgr.exe"}
_RISKY = re.compile(r"uninstall|kaldır|unload|reset|unins\d|regedit|msconfig|recoverydrive|mdsched|cleanmgr|WF\.msc|services\.msc", re.I)


def plain(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


class Apps:
    def __init__(self):
        self._cache = Store("apps", [])
        self._apps = [tuple(a) for a in self._cache.value]
        if self._apps:  # asking Windows takes a second, so start with the list from last time
            threading.Thread(target=self._list, name="app list", daemon=True).start()
        else:
            self._list()
        self.browsers = self._find_browsers()

    def _list(self) -> None:
        script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            self._apps = [(a["Name"], a["AppID"]) for a in json.loads(out.stdout.decode("utf-8"))]
        except ValueError:
            logging.getLogger("luk").warning("Windows gave no list of apps")
            return
        if self._apps != [tuple(a) for a in self._cache.value]:
            self._cache.set(self._apps)

    def find(self, name: str) -> tuple[str, str] | None:
        """Return (spoken name, id) of the installed app that best fits."""
        wanted = re.sub(r"^(the|my) | (app|application|program)$", "", plain(name))
        if not wanted:
            return None
        if wanted in EXECUTABLES:
            return wanted.title(), EXECUTABLES[wanted]
        if alias := ALIASES.get(wanted):
            for app, app_id in self._apps:
                if alias == app.lower():
                    return app, app_id
                if alias in app_id.lower():
                    return "CMD" if wanted == "cmd" else wanted.title(), app_id
        for app, app_id in self._apps:
            if plain(app) == wanted:
                return app, app_id
        inside = [(a, i) for a, i in self._apps if all(re.search(rf"\b{re.escape(w)}", plain(a)) for w in wanted.split())]
        if inside:
            return min(inside, key=lambda a: (bool(_RISKY.search(a[0])), len(a[0])))
        joined = {plain(a).replace(" ", ""): (a, i) for a, i in self._apps}
        close = difflib.get_close_matches(wanted.replace(" ", ""), joined, 1, 0.8)
        return joined[close[0]] if close else None

    def confirm(self, application_name: str) -> str | None:
        found = self.find(application_name)
        if found and _RISKY.search(" ".join(found)):
            return f"{found[0]} can change your system. Shall I open it?"
        return None

    def open(self, application_name: str) -> str:
        found = self.find(application_name)
        if not found:
            raise ToolError(f"I can't find an application called {application_name}.")
        name, app_id = found
        if app_id in EXECUTABLES.values() or re.match(r"[a-z]{3,}://", app_id):
            os.startfile(app_id)
        else:
            os.startfile(f"shell:AppsFolder\\{app_id}")  # half a second sooner than through explorer.exe
        return f"Opening {name}."

    @staticmethod
    def _find_browsers() -> dict[str, str]:
        known = {"zen.exe": "zen", "chrome.exe": "chrome", "msedge.exe": "edge",
                 "firefox.exe": "firefox", "brave.exe": "brave"}
        found = {}
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\Clients\StartMenuInternet") as key:
                    names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
                    for name in names:
                        command = winreg.QueryValue(key, name + r"\shell\open\command")
                        path = command.split('"')[1] if command.startswith('"') else command
                        word = known.get(os.path.basename(path).lower())
                        if word and os.path.exists(path):
                            found[word] = path
            except OSError:
                continue
        return found
