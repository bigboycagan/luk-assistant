"""What a tool is."""
from collections.abc import Callable
from dataclasses import dataclass, field


class ToolError(Exception):
    """The message is spoken to the user."""


@dataclass
class Tool:
    name: str
    description: str
    run: Callable[..., str]  # returns the sentence LUK says
    parameters: dict[str, dict] = field(default_factory=dict)
    confirm: Callable[..., str | None] = lambda **_: None  # the question to ask first, or None if safe
    notice: str = ""  # said before a slow tool starts
    background: bool = False  # takes minutes: runs on its own, and LUK announces the result
    step: bool = False  # its result may call for another step
    quiet: bool = False  # LUK sleeps afterwards, because other sound follows

    def schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": self.parameters, "required": list(self.parameters)}}}
