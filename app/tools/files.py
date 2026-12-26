"""Find and open files, from an index of the user's own folders. There is no tool that deletes."""
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from app.tools.base import ToolError

_SKIP = {"node_modules", "venv", "__pycache__", "appdata", "site-packages", "$recycle.bin"}
_FILLER = {"my", "the", "a", "file", "files", "folder", "folders", "project", "projects", "called", "named", "document",
           "directory", "for", "me", "please"}
_FOLDER_WORDS = {"folder", "folders", "project", "projects", "directory"}
RUNS_CODE = {".exe", ".bat", ".cmd", ".com", ".ps1", ".vbs", ".js", ".jse", ".wsf", ".msi", ".scr", ".reg", ".lnk", ".hta",
             ".jar", ".py", ".pyw", ".url", ".msc", ".cpl", ".appx", ".msix", ".chm", ".application"}
AUDIO = {".mp3", ".flac", ".wav", ".m4a", ".ogg", ".opus", ".aac", ".wma"}
KNOWN = {"desktop": "Desktop", "downloads": "Downloads", "documents": "Documents", "pictures": "Pictures", "music": "Music",
         "videos": "Videos"}
_LAST = re.compile(r"(it|that|this|(the |that |this )?(file|folder|project|one|document))")


@dataclass(frozen=True)
class Entry:
    path: str
    name: str  # lower case, letters and digits only
    folder: bool
    depth: int
    modified: float


def squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


class Files:
    def __init__(self, folders: list[str], limit: int = 300_000):
        self._roots = [Path(f).expanduser() for f in folders]
        self._limit = limit
        self._entries: list[Entry] = []
        self._ready = threading.Event()
        self._scanned = 0.0
        self.last: str | None = None  # what "that folder" or "it" means
        threading.Thread(target=self._scan, name="file index", daemon=True).start()

    def _scan(self) -> None:
        found: list[Entry] = []
        waiting = deque((root, 0) for root in self._roots if root.is_dir())
        while waiting and len(found) < self._limit:
            folder, depth = waiting.popleft()
            try:
                with os.scandir(folder) as items:
                    for item in items:
                        is_folder = item.is_dir(follow_symlinks=False)
                        if is_folder and (item.name.lower() in _SKIP or item.name.startswith(".")):
                            continue
                        changed = item.stat(follow_symlinks=False).st_mtime
                        found.append(Entry(item.path, squash(item.name), is_folder, depth, changed))
                        if is_folder and depth < 8:
                            waiting.append((item.path, depth + 1))
            except OSError:
                continue
        self._entries, self._scanned = found, time.monotonic()
        self._ready.set()

    def _index(self) -> list[Entry]:
        if not self._ready.wait(8):
            raise ToolError("I am still indexing your files. Try again in a moment.")
        if time.monotonic() - self._scanned > 300:
            self._scanned = time.monotonic()
            threading.Thread(target=self._scan, name="file index", daemon=True).start()
        return self._entries

    def search(self, query: str, kinds: set[str] | None = None) -> list[Entry]:
        words = re.findall(r"\w+", query.lower())
        keys = [squash(w) for w in words if w not in _FILLER] or [squash(w) for w in words]
        whole = "".join(keys)
        if not whole:
            return []
        wants_folder = bool(_FOLDER_WORDS & set(words))
        hits = [e for e in self._index() if all(k in e.name for k in keys)
                and (kinds is None or (not e.folder and Path(e.path).suffix.lower() in kinds))]

        def rank(e: Entry):
            exact = whole in (e.name, squash(Path(e.path).stem))
            return (wants_folder and not e.folder, not exact, not e.name.startswith(whole),
                    len(e.name) - len(whole) + 3 * e.depth, -e.modified)

        return [e for e in sorted(hits, key=rank)[:200] if os.path.exists(e.path)]

    def find_file(self, filename: str) -> str:
        hits = self.search(filename)
        if not hits:
            raise ToolError(f"I found nothing called {filename} in your folders.")
        best = hits[0]
        self.last = best.path
        kind = "folder" if best.folder else "file"
        others = f" {len(hits) - 1} other names match too." if len(hits) > 1 else ""
        return f"I found the {kind} {Path(best.path).name}, in {Path(best.path).parent.name}.{others}"

    def resolve(self, path: str) -> str:
        spoken = path.strip().strip('"').lower()
        if _LAST.fullmatch(spoken):
            if not self.last:
                raise ToolError("I don't know which one you mean. Ask me to find it first.")
            return self.last
        known = re.sub(r"^(the|my) | folder$", "", spoken)
        if known in KNOWN:
            return str(Path.home() / KNOWN[known])
        if os.path.isabs(path) and os.path.exists(path):
            return path
        if hits := self.search(path):
            return hits[0].path
        raise ToolError(f"I can't find {path}.")

    def confirm(self, path: str) -> str | None:
        target = Path(self.resolve(path))
        if target.is_file() and target.suffix.lower() in RUNS_CODE:
            return f"{target.name} is a program or a script. Shall I run it?"
        return None

    def open_file(self, path: str) -> str:
        target = self.resolve(path)
        if not os.path.exists(target):
            raise ToolError(f"{Path(target).name} is no longer there.")
        self.last = target
        os.startfile(target)
        return f"Opening {Path(target).name}."
