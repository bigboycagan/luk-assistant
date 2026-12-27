"""Other programs that lend Mark their tools, over the Model Context Protocol. The user names them, and they run on this PC.

Only servers that are started by a command are spoken to, one JSON message to a line. What they answer is text of others."""
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import threading
import time

from app.coworker.server import _Leash
from app.memory.store import Store

log = logging.getLogger("luk")
PATIENCE = 60  # seconds for one answer
MOST = 24  # tools of all servers together: each one takes room in Mark's memory
_SET = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


class PlugError(Exception):
    pass


def split(command: str) -> tuple[dict[str, str], list[str]]:
    """KEY=value parts in front, and the command itself. Paths keep their backslashes."""
    parts = [p[1:-1] if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'" else p for p in shlex.split(command, posix=False)]
    env = {}
    while parts and _SET.match(parts[0]):
        name, _, value = parts.pop(0).partition("=")
        env[name] = value.strip("\"'")
    return env, parts


class Plug:
    """One server."""

    def __init__(self, name: str, command: str):
        self.name, self.tools = name, []
        self._next, self._answers, self._came = 0, {}, threading.Condition()
        env, parts = split(command)
        program = shutil.which(parts[0]) if parts else None
        if not program:
            raise PlugError(f"{name}: the program {parts[0] if parts else ''} is not on this PC.")
        clean = {k: v for k, v in os.environ.items() if not re.search(r"^QT_|KEY|TOKEN|SECRET|PASSWORD", k, re.I)}
        self._leash = _Leash()
        self._process = subprocess.Popen([program, *parts[1:]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={**clean, **env},
                                         creationflags=subprocess.CREATE_NO_WINDOW)
        self._leash.hold(self._process)
        threading.Thread(target=self._listen, name=f"plug {name}", daemon=True).start()

    def open(self) -> None:
        self._ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "LUK", "version": "1"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        found, more = [], {}
        while True:
            answer = self._ask("tools/list", more)
            found += answer.get("tools") or []
            if not (next_page := answer.get("nextCursor")) or len(found) > 200:
                break
            more = {"cursor": next_page}
        self.tools = found

    def _send(self, message: dict) -> None:
        try:
            self._process.stdin.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")
            self._process.stdin.flush()
        except (OSError, ValueError) as error:
            raise PlugError(f"{self.name} is not running any more.") from error

    def _listen(self) -> None:
        for line in self._process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            if "method" in message:
                if "id" in message:  # it wants something from us: only a ping gets an answer
                    ok = {"result": {}} if message["method"] == "ping" else {"error": {"code": -32601, "message": "not offered"}}
                    try:
                        self._send({"jsonrpc": "2.0", "id": message["id"], **ok})
                    except PlugError:
                        break
                continue
            with self._came:
                self._answers[message.get("id")] = message
                self._came.notify_all()
        with self._came:
            self._answers[None] = {}
            self._came.notify_all()

    def _ask(self, method: str, parameters: dict, stop: threading.Event | None = None) -> dict:
        with self._came:
            self._next += 1
            number = self._next
        self._send({"jsonrpc": "2.0", "id": number, "method": method, "params": parameters})
        until = time.monotonic() + PATIENCE
        with self._came:
            while number not in self._answers:
                if None in self._answers:
                    raise PlugError(f"{self.name} ended.")
                if time.monotonic() > until or stop and stop.is_set():
                    raise PlugError(f"{self.name} did not answer in time.")
                self._came.wait(0.2)
            answer = self._answers.pop(number)
        if "error" in answer:
            raise PlugError(f"{self.name}: {str(answer['error'].get('message'))[:300]}")
        return answer.get("result") or {}

    def call(self, tool: str, arguments: dict, stop: threading.Event) -> str:
        answer = self._ask("tools/call", {"name": tool, "arguments": arguments}, stop)
        text = "\n".join(p.get("text") or f"({p.get('type')}, left out)" for p in answer.get("content") or [])
        return ("Error: " if answer.get("isError") else "") + (text or json.dumps(answer.get("structuredContent") or "(no answer)", ensure_ascii=False))

    def close(self) -> None:
        self._leash.end()
        self._leash.close()


class Plugs:
    def __init__(self, store: Store | None = None):
        self.store = store or Store("mark_plugs", {})  # {name: command}, written by the user alone
        self._open: dict[str, Plug] = {}
        self._tools: dict[str, tuple[Plug, dict]] = {}
        self.faults: list[str] = []

    def add(self, name: str, command: str) -> None:
        self.store.set({**self.store.value, name: command})

    def remove(self, name: str) -> bool:
        there = name in self.store.value
        self.store.set({k: v for k, v in self.store.value.items() if k != name})
        return there

    def start(self) -> list[dict]:
        """Start all of them at once, and give their tools in the form that Mark's model takes."""
        self.close()

        def begin(name: str, command: str) -> None:
            plug = None
            try:
                plug = Plug(name, command)
                plug.open()
                self._open[name] = plug
            except (PlugError, OSError, ValueError) as error:
                log.warning("plug: %s", error)
                self.faults.append(str(error))
                if plug:
                    plug.close()

        jobs = [threading.Thread(target=begin, args=item, daemon=True) for item in self.store.value.items()]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join(PATIENCE * 2)
        offered = []
        for name, plug in sorted(self._open.items()):
            for tool in plug.tools:
                full = re.sub(r"[^\w-]", "_", f"{name}__{tool.get('name')}")[:64]
                if len(offered) >= MOST or full in self._tools:
                    continue
                self._tools[full] = (plug, tool)
                offered.append({"type": "function", "function": {"name": full, "description": str(tool.get("description") or "")[:300], "parameters": tool.get("inputSchema") or {"type": "object", "properties": {}}}})
        return offered

    def has(self, name: str) -> bool:
        return name in self._tools

    def reads(self, name: str) -> bool:
        """Whether the server says that this tool changes nothing."""
        return bool((self._tools[name][1].get("annotations") or {}).get("readOnlyHint"))

    def call(self, name: str, arguments: dict, stop: threading.Event) -> str:
        plug, tool = self._tools[name]
        try:
            return plug.call(tool["name"], arguments, stop)
        except PlugError as error:
            return f"Error: {error}"

    def close(self) -> None:
        for plug in self._open.values():
            plug.close()
        self._open, self._tools, self.faults = {}, {}, []
