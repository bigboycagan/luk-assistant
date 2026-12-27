"""Modes and protocols: one phrase that runs several plain commands."""
import re

from app.memory.store import Store
from app.tools.base import ToolError

DEFAULTS = {
    "work": ["open visual studio code", "open chrome", "set the volume to 30 percent"],
    "game": ["free the graphics card", "open steam", "set the volume to 60 percent"],
}


_SAY = re.compile(r"(?:say|tell me) [\"\u201c']?(.+?)[\"\u201d']?", re.I)


class Modes:
    def __init__(self, box, store: Store | None = None):
        self._box, self._store = box, store or Store("modes", DEFAULTS)

    @property
    def names(self) -> list[str]:
        return list(self._store.value)

    def steps(self, name: str) -> list[str]:
        return self._store.value.get(name, [])

    def delete(self, name: str) -> str:
        name = name.lower().strip()
        if name not in self._store.value:
            raise ToolError(f"I know no protocol called {name}.")
        self._store.set({k: v for k, v in self._store.value.items() if k != name})
        return f"The {name} protocol is gone, sir."

    def _route(self, step: str):
        if m := _SAY.fullmatch(step):
            return "say", {"words": m[1]}
        from app.tools import router  # it needs the toolbox, so it cannot be imported earlier

        found = router.route(step, self._box)
        return found if found and found[0] not in ("start_mode", "save_mode", "coworker", "forget", "forget_mode") else None

    def start(self, name: str) -> str:
        steps = self._store.value.get(name.lower().strip())
        if not steps:
            raise ToolError(f"I know no {name} mode. I have {' and '.join(self.names)}.")
        said, spoken = [], []
        for step in steps:
            if not (found := self._route(step)):
                said.append(f"I could not {step}.")
                continue
            if found[0] == "say":
                spoken.append(found[1]["words"].rstrip(".") + ".")
                continue
            said.append(self._box.call(*found))
            if self._box.gate.pending:
                return " ".join([*spoken, *said])
        trouble = [s for s in said if re.search(r"can't|cannot|could not|wrong", s)]
        return " ".join([*(spoken or [f"{name.capitalize()} mode is on."]), *trouble])

    def save(self, name: str, steps: str) -> str:
        """steps is spoken: 'open Chrome, play lofi on YouTube and mute the sound'."""
        name = name.lower().strip()
        parts = [p.strip(" .") for p in re.split(r",\s*(?:and |then )*|\s+(?:and|then)\s+(?=(?:open|close|play|set|turn|mute|unmute|free|lock|search|start|launch|pause|stop|say|shuffle|minimi[sz]e)\b)",
                                                 steps) if p and p.strip(" .")]
        if unknown := [p for p in parts if not self._route(p)]:
            raise ToolError(f"I don't know how to do this step: {unknown[0]}. I haven't saved it.")
        self._store.set({**self._store.value, name: parts})
        return f"Saved. Say {name}, and I'll do {len(parts)} thing{'s' if len(parts) != 1 else ''}."

    def tell(self) -> str:
        return "I know " + "; ".join(f"{name} mode: {', '.join(steps)}" for name, steps in self._store.value.items()) + "."
