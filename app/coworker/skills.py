"""Mark's skills: short text files that teach it how to do a kind of task well.

Built-in skills ship with LUK in this folder. The user and Mark can add more, which live in the data folder and can be switched
off, edited, versioned and rolled back. Only the skills a task needs are loaded, so the big model's limited context is not filled.
"""
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.memory.store import FOLDER, Store

BUILTIN = Path(__file__).parent / "skills"
USER = FOLDER / "skills"
_FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.S)
_UI = re.compile(r"\b(ui|interface|page|site|website|web|app|screen|dashboard|button|css|html|component|design|layout|style|"
                 r"styling|frontend|front-end|form|menu|animation|animate|landing|theme|responsive|glass|colour|color|font|typography)\b", re.I)


@dataclass
class Skill:
    name: str
    when: str
    body: str
    builtin: bool
    version: int = 1
    enabled: bool = True
    path: Path | None = field(default=None)


def _parse(text: str, builtin: bool, path: Path) -> Skill:
    meta, body = {}, text.strip()
    if m := _FRONT.match(text):
        for line in m[1].splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                meta[key.strip().lower()] = value.strip()
        body = m[2].strip()
    try:
        version = int(meta.get("version", 1) or 1)
    except ValueError:
        version = 1
    return Skill(meta.get("name") or path.stem, meta.get("when", ""), body, builtin, version, True, path)


class Skills:
    """The whole library: what is there, what is relevant to a task, and the short guidance to hand the model."""

    def __init__(self, store: Store | None = None):
        self._state = store or Store("skills", {})  # {"off": [names], "history": [...], "used": {project: [names]}}
        USER.mkdir(parents=True, exist_ok=True)
        (USER / "versions").mkdir(exist_ok=True)

    def all(self) -> list[Skill]:
        """Every skill, user ones overriding a built-in of the same name, each marked on or off."""
        off = {n.lower() for n in self._state.value.get("off", [])}
        found: dict[str, Skill] = {}
        for folder, builtin in ((BUILTIN, True), (USER, False)):
            for path in sorted(folder.glob("*.md")):
                if path.name == "DESIGN_SYSTEM.md":
                    continue
                try:
                    skill = _parse(path.read_text(encoding="utf-8"), builtin, path)
                except OSError:
                    continue
                skill.enabled = skill.name.lower() not in off
                found[skill.name.lower()] = skill
        return list(found.values())

    def enabled(self) -> list[Skill]:
        return [s for s in self.all() if s.enabled]

    def is_ui(self, task: str) -> bool:
        return bool(_UI.search(task or ""))

    def relevant(self, task: str, limit: int = 2) -> list[Skill]:
        """The few skills whose activation words best match the task. A UI task always also gets the Design Critic."""
        words = set(re.findall(r"[a-z]{3,}", (task or "").lower()))
        scored = []
        for skill in self.enabled():
            hay = set(re.findall(r"[a-z]{3,}", f"{skill.name} {skill.when}".lower()))
            if score := len(words & hay):
                scored.append((score, skill))
        scored.sort(key=lambda pair: -pair[0])
        picked = [skill for _, skill in scored[:limit]]
        if self.is_ui(task):
            for want in ("Web Craft", "Design Critic"):
                if not any(s.name == want for s in picked):
                    if extra := next((s for s in self.enabled() if s.name == want), None):
                        picked.append(extra)
        return picked[:3]  # keep the big model's context short

    def brief(self, task: str, budget: int = 6500) -> str:
        """The short guidance to drop into Mark's first message: the UI workflow when it fits, then the trimmed relevant skills."""
        picked = self.relevant(task)
        if not picked:
            return ""
        parts = []
        if self.is_ui(task):
            parts.append(
                "This is a UI task, so take design seriously. Workflow: understand the current design, plan the visual direction, "
                "build it, then RUN and look at the real result (look_at_page and try_page for web, run_python for a window), review it with the "
                "Design Critic skill, fix what is weak, and only then hand over. A global design system is in DESIGN_SYSTEM.md "
                "(read_skill(\"DESIGN_SYSTEM\")), and read_skill(\"name\") gives any skill in full. Avoid AI-slop: unnecessary gradients, "
                "too many rounded cards, random glows, pointless animation, uneven spacing, a default component-library look.")
        picked.sort(key=lambda s: s.name != "Web Craft")
        for number, skill in enumerate(picked):
            room = max(300, (budget - sum(len(p) for p in parts)) if number == 0 and self.is_ui(task) else 900)
            body = skill.body if len(skill.body) <= room else skill.body[:room].rsplit("\n", 1)[0] + f'\n[... read_skill("{skill.name}") for the rest]'
            parts.append(f"Skill — {skill.name} (use when {skill.when}):\n{body}")
        return "\n\n".join(parts)

    def read(self, name: str) -> str:
        if name.lower().replace("_", " ").replace("-", " ") in ("design system",):
            try:
                return (BUILTIN / "DESIGN_SYSTEM.md").read_text(encoding="utf-8")
            except OSError:
                return "The design system file is missing."
        for skill in self.all():
            if skill.name.lower() == name.lower() or (skill.path and skill.path.stem == name.lower()):
                return f"{skill.name} (version {skill.version}; use when {skill.when})\n\n{skill.body}"
        return f'There is no skill called "{name}". Use list_files on skills, or write_skill to make one.'

    def catalogue(self) -> str:
        """A one-line-per-skill list for the model to see what it can call on."""
        return "\n".join(f"- {s.name}: {s.when}" for s in self.enabled())

    def write(self, name: str, when: str, body: str, project: str | None = None) -> int:
        """Save a new skill, or a new version of one, keeping the old version for rollback."""
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "skill"
        path, version = USER / f"{slug}.md", 1
        if path.exists():
            old = _parse(path.read_text(encoding="utf-8"), False, path)
            version = old.version + 1
            (USER / "versions" / f"{slug}.v{old.version}.md").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        path.write_text(f"---\nname: {name}\nwhen: {when.strip()}\nversion: {version}\n---\n{body.strip()}\n", encoding="utf-8")
        self._log("wrote" if version == 1 else "updated", name, version, project)
        return version

    def set_enabled(self, name: str, on: bool) -> None:
        off = {n.lower() for n in self._state.value.get("off", [])}
        off.discard(name.lower()) if on else off.add(name.lower())
        self._state.set({**self._state.value, "off": sorted(off)})

    def delete(self, name: str) -> bool:
        """Delete a user skill (keeping a copy to roll back). A built-in can only be switched off."""
        for skill in self.all():
            if not skill.builtin and skill.name.lower() == name.lower() and skill.path:
                (USER / "versions" / f"{skill.path.stem}.v{skill.version}.deleted.md").write_text(skill.path.read_text(encoding="utf-8"), encoding="utf-8")
                skill.path.unlink()
                self._log("deleted", name, skill.version, None)
                return True
        return False

    def rollback(self, name: str) -> bool:
        """Restore a user skill's most recent earlier version."""
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        saved = sorted((USER / "versions").glob(f"{slug}.v*.md"), key=lambda p: p.stat().st_mtime)
        saved = [p for p in saved if ".deleted" not in p.name]
        if not saved:
            return False
        (USER / f"{slug}.md").write_text(saved[-1].read_text(encoding="utf-8"), encoding="utf-8")
        self._log("rolled back", name, 0, None)
        return True

    def used(self, project: str | None, skills: list[Skill]) -> None:
        if not project or not skills:
            return
        record = dict(self._state.value.get("used", {}))
        names = sorted({*record.get(project, []), *(s.name for s in skills)})
        record[project] = names
        self._state.set({**self._state.value, "used": record})

    @property
    def history(self) -> list[dict]:
        return self._state.value.get("history", [])

    def _log(self, action: str, name: str, version: int, project: str | None) -> None:
        entry = {"at": time.strftime("%Y-%m-%dT%H:%M"), "action": action, "name": name, "version": version}
        if project:
            entry["project"] = project
        self._state.set({**self._state.value, "history": [*self._state.value.get("history", []), entry][-200:]})
