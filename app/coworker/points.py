"""Points to go back to. Before each message of the user Mark's talk is kept, and with it every file as it was before Mark changed it.

It covers what Mark's own tools change. What programs and commands do to files is not seen here."""
import difflib
import hashlib
import json
import logging
import shutil
import time
from pathlib import Path

log = logging.getLogger("luk")
MOST = 30  # points of one project
LARGE = 5 << 20  # bytes: larger files are not kept


class Points:
    def __init__(self, place: Path, root: Path):
        self._place, self._root = place, root
        try:
            self._list: list[dict] = json.loads((place / "points.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._list = []

    @property
    def all(self) -> list[dict]:
        """Oldest first: {"said", "at", "files"}."""
        return self._list

    def _write(self) -> None:
        self._place.mkdir(parents=True, exist_ok=True)
        draft = self._place / "points.tmp"
        draft.write_text(json.dumps(self._list, ensure_ascii=False), encoding="utf-8")
        draft.replace(self._place / "points.json")

    def __bool__(self) -> bool:
        return True

    def begin(self, said: str, talk: dict) -> None:
        """A message of the user comes. talk is all that belongs to the conversation until then."""
        number = max((p["id"] for p in self._list), default=0) + 1
        self._place.mkdir(parents=True, exist_ok=True)
        (self._place / f"talk{number}.json").write_text(json.dumps(talk, ensure_ascii=False), encoding="utf-8")
        self._list.append({"id": number, "said": said[:2000], "at": time.time(), "files": {}})
        while len(self._list) > MOST:
            (self._place / f"talk{self._list.pop(0)['id']}.json").unlink(missing_ok=True)
        self._write()

    def keep(self, path: Path, own: str | None) -> None:
        """The file is about to change. own is the mark of a file that Mark wrote itself."""
        if not self._list:
            return
        name, files = path.relative_to(self._root).as_posix(), self._list[-1]["files"]
        if name in files:
            return
        if not path.exists():
            files[name] = None
        elif path.stat().st_size > LARGE:
            return
        else:
            data = path.read_bytes()
            mark = hashlib.sha256(data).hexdigest()
            self._place.mkdir(parents=True, exist_ok=True)
            if not (self._place / mark).exists():
                (self._place / mark).write_bytes(data)
            files[name] = [mark, own]
        self._write()

    def before(self, index: int = 0) -> dict[str, list | None]:
        """How each file was when that point began."""
        found: dict[str, list | None] = {}
        for point in reversed(self._list[index:]):
            found.update(point["files"])
        return found

    def content(self, kept: list | None) -> bytes | None:
        return (self._place / kept[0]).read_bytes() if kept else None

    def talk(self, index: int) -> dict:
        return json.loads((self._place / f"talk{self._list[index]['id']}.json").read_text(encoding="utf-8"))

    def cut(self, index: int) -> None:
        for point in self._list[index:]:
            (self._place / f"talk{point['id']}.json").unlink(missing_ok=True)
        del self._list[index:]
        self._write()

    def forget(self) -> None:
        shutil.rmtree(self._place, ignore_errors=True)
        self._list = []

    def each(self) -> list[tuple[str, str, str]]:
        """(name, "new", "changed" or "deleted", the diff) for each file that Mark changed since the first point."""
        parts = []
        for name, kept in sorted(self.before().items()):
            path = self._root / name
            old, new = self.content(kept) or b"", path.read_bytes() if path.is_file() else b""
            if old == new and bool(kept) == path.is_file():
                continue
            state = "deleted" if not path.is_file() else "changed" if kept else "new"
            if b"\0" in old[:4000] + new[:4000]:
                parts.append((name, state, ""))
                continue
            lines = [data.decode("utf-8", "replace").splitlines() for data in (old, new)]
            parts.append((name, state, "\n".join(difflib.unified_diff(*lines, name if kept else "(new)", name if path.is_file() else "(deleted)", lineterm="", n=2))))
        return parts

    def changes(self, most: int = 9000) -> str:
        """All of it as one diff, for the model."""
        text = "\n\n".join(diff or f"{name}: {'an empty' if state == 'new' else 'not a text'} file, {state}" for name, state, diff in self.each())
        return text if len(text) <= most else text[:most] + f"\n[... {len(text) - most} characters left out, read the files for the rest ...]"
