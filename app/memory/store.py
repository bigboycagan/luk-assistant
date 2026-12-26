"""What LUK keeps between starts: facts the user asked it to remember, reminders and modes. Plain JSON on this PC."""
import json
import os
import threading
from pathlib import Path

from app.configuration.settings import ROOT

FOLDER = Path(os.environ.get("LUK_DATA", ROOT / "data"))  # tests use a folder of their own


class Store:
    """One JSON file. Every change is written at once, through a temporary file so a crash cannot damage it."""

    def __init__(self, name: str, default, folder: Path = FOLDER):
        self._path, self._lock = folder / f"{name}.json", threading.Lock()
        self.value = json.loads(self._path.read_text(encoding="utf-8")) if self._path.exists() else default

    def set(self, value) -> None:
        with self._lock:
            self.value = value
            self._path.parent.mkdir(exist_ok=True)
            draft = self._path.with_suffix(".tmp")
            draft.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
            draft.replace(self._path)
