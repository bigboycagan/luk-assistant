"""Starts Mark in llama.cpp's own server, talks to it, and makes sure that it ends with LUK."""
import ctypes
import json
import logging
import os
import secrets
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from ctypes import wintypes
from pathlib import Path

import httpx

from app.configuration.settings import ROOT, Settings
from app.llm.api import Requests, client, is_local
from app.llm.ollama import OllamaError

log = logging.getLogger("luk")
FOLDER = ROOT / "models"


class ServerError(RuntimeError):
    """The message is for the user."""


class _Leash:
    """A Windows job that ends its programs when LUK ends, however that happens."""

    def __init__(self):
        class Basic(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", wintypes.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                        ("e", wintypes.DWORD), ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

        self._api = ctypes.WinDLL("kernel32", use_last_error=True)
        self._api.CreateJobObjectW.restype = wintypes.HANDLE
        self._api.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        self._api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        self._api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self._api.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self._api.CloseHandle.argtypes = [wintypes.HANDLE]
        self._job = self._api.CreateJobObjectW(None, None)
        limits = Extended()
        limits.basic.flags = 0x2000  # end everything when the last handle closes
        self._api.SetInformationJobObject(self._job, 9, ctypes.byref(limits), ctypes.sizeof(limits))

    def hold(self, process: subprocess.Popen) -> None:
        if not self._api.AssignProcessToJobObject(self._job, int(process._handle)):
            log.warning("could not tie %s to LUK", process.args[0])

    def end(self) -> None:
        self._api.TerminateJobObject(self._job, 1)

    def close(self) -> None:
        self._api.CloseHandle(self._job)


def files(settings: Settings) -> tuple[Path, Path, Path | None, Path | None]:
    """(program, model, second part, eyes). The last two are optional."""
    place = lambda name: (Path(name) if Path(name).is_absolute() else FOLDER / name) if name else None  # noqa: E731
    return place(settings.coworker_program), place(settings.coworker_model), place(settings.coworker_model_extra), place(settings.coworker_eyes)


def near(settings: Settings) -> bool:
    """Whether Mark runs on this PC, and so needs the graphics card for itself."""
    return not settings.coworker_address or is_local(settings.coworker_address)


def installed(settings: Settings) -> bool:
    if settings.coworker_address:
        return bool(settings.coworker_name)
    return all(part is None or part.exists() for part in files(settings))


class Reply:
    """One answer of the model: what it says and the tools it wants."""

    def __init__(self):
        self.text, self.thought, self.calls, self.finish = "", "", [], ""
        self.tokens = self.prompt = 0
        self.speed = 0.0

    def message(self) -> dict:
        message = {"role": "assistant", "content": self.text}
        if self.calls:
            message["tool_calls"] = [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in self.calls]
        return message


# What every llama.cpp and every model file understands. Used when the faster way does not start
def free_card() -> int:
    """MiB that are really free on the graphics card. The model's own count leaves out what Windows keeps for other programs, half a gigabyte."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=6, creationflags=subprocess.CREATE_NO_WINDOW)
        return int(out.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def fitted(options: list[str], free: int) -> list[str]:
    """The options with a cache that fits beside LUK's ears and the other programs. Measured: with 6560 MiB free, 1400 run well and 1758 end in a crash."""
    if "--moe-cache-fit" not in options or "--moe-cache-mib" in options or not free or free > 11000:
        return options
    room = min(free - 5160, 2400)
    return [*options, "--moe-cache-mib", str(room)] if room >= 200 else list(PLAIN)


PLAIN = ["-ngl", "99", "--n-cpu-moe", "32", "-t", "10", "-ub", "1024", "-b", "2048"]


class ModelServer:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._options = list(settings.coworker_options)
        self._process: subprocess.Popen | None = None
        self._leash: _Leash | None = None
        self._client: httpx.Client | None = None
        self._log = ROOT / "coworker.log"

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def _command(self, port: int) -> list[str]:
        s = self._settings
        program, model, extra, eyes = files(s)
        # On the card it would see faster, but then the experts have less room and it writes a third slower
        return [str(program), "-m", str(model), *(["--ple", str(extra)] if extra else []), *(["--mmproj", str(eyes), "--no-mmproj-offload"] if eyes else []),
                "--host", "127.0.0.1", "--port", str(port), "--no-ui", "--jinja", "--parallel", "1", "-c", str(s.coworker_context), *self._options]

    def start(self, stop: threading.Event, patience: float = 300) -> float:
        """Load the model. Returns how many seconds that took."""
        if not installed(self._settings):
            raise ServerError("The files of Mark are missing.")
        self._options = fitted(list(self._settings.coworker_options), free_card())
        try:
            return self._load(stop, patience)
        except ServerError as error:
            if stop.is_set() or self._options == PLAIN:
                raise
            if "--moe-cache-mib" in self._options:  # something else took room on the card meanwhile
                log.warning("Mark did not start (%s), so it tries again with less", error)
                at = self._options.index("--moe-cache-mib") + 1
                self._options[at] = str(max(200, int(self._options[at]) - 600))
                try:
                    return self._load(stop, patience)
                except ServerError as error:
                    if stop.is_set():
                        raise
                    log.warning("Mark did not start (%s), so it tries the plain way", error)
            self._options = PLAIN
            return self._load(stop, patience)

    def _load(self, stop: threading.Event, patience: float) -> float:
        begun = time.perf_counter()
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        key = secrets.token_hex(16)
        self._leash = _Leash()
        with open(self._log, "w", encoding="utf-8") as out:
            self._process = subprocess.Popen(self._command(port), stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=files(self._settings)[0].parent,
                                             env={**os.environ, "LLAMA_API_KEY": key}, creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        self._leash.hold(self._process)
        self._client = httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"Authorization": f"Bearer {key}"}, timeout=httpx.Timeout(900, connect=5), trust_env=False)
        while time.perf_counter() - begun < patience:
            if stop.is_set():
                self.stop()
                raise ServerError("Stopped.")
            if self._process.poll() is not None:
                reason = self._reason()
                self.stop()
                raise ServerError(reason)
            try:
                if self._client.get("/health", timeout=2).status_code == 200:
                    took = time.perf_counter() - begun
                    log.info("Mark is ready after %.1f s", took)
                    return took
            except httpx.HTTPError:
                pass
            stop.wait(0.5)
        self.stop()
        raise ServerError(f"Mark did not load within {patience / 60:.0f} minutes.")

    def _reason(self) -> str:
        text = self._log.read_text(encoding="utf-8", errors="replace")[-6000:] if self._log.exists() else ""
        log.warning("Mark ended:\n%s", text[-1500:])
        if any(sign in text.lower() for sign in ("out of memory", "failed to allocate", "unable to allocate", "bad_alloc")):
            return "There was not enough memory for Mark."
        if any(sign in text.lower() for sign in ("error loading model", "failed to load model", "unknown model architecture")):
            return "Mark's model file could not be read. It may be damaged, or too new for this llama.cpp."
        return "Mark stopped working."

    wrote = 0  # letters of the call that is being written
    on_call = staticmethod(lambda name, arguments: None)  # hears which tool is being written, with the first letters of its arguments

    def chat(self, messages: list[dict], tools: list[dict], effort: str, stop: threading.Event, on_text: Callable[[str, bool], None] = lambda text, thought: None,
             limit: int = 12000) -> Reply:
        """One answer, as it is written. on_text gets each piece, and whether it is only a thought."""
        body = {"messages": messages, "tools": tools, "stream": True, "stream_options": {"include_usage": True}, "max_tokens": limit, "reasoning_effort": effort,
                "temperature": 0.6, "top_p": 0.95, "cache_prompt": True}
        reply, calls, self.wrote = Reply(), {}, 0
        lines = self._lines(body)
        try:
            for data in lines:
                if stop.is_set():
                    break  # closing the connection stops the model
                if usage := data.get("usage"):
                    reply.tokens, reply.prompt = usage.get("completion_tokens", 0), usage.get("prompt_tokens", 0)
                if timings := data.get("timings"):
                    reply.speed = timings.get("predicted_per_second", 0.0)
                for choice in data.get("choices") or []:
                    delta = choice.get("delta") or {}
                    reply.finish = choice.get("finish_reason") or reply.finish
                    if piece := delta.get("reasoning_content") or delta.get("reasoning"):
                        reply.thought += str(piece)
                        on_text(str(piece), True)
                    if piece := delta.get("content"):
                        reply.text += piece
                        on_text(piece, False)
                    for part in delta.get("tool_calls") or []:
                        call = calls.setdefault(part.get("index", 0), {"id": "", "name": "", "arguments": ""})
                        function = part.get("function") or {}
                        call["id"] = part.get("id") or call["id"]
                        call["name"] += function.get("name") or ""
                        if len(call["arguments"]) < 400:
                            self.on_call(call["name"], call["arguments"] + (function.get("arguments") or ""))
                        call["arguments"] += function.get("arguments") or ""
                        self.wrote = len(call["arguments"])
        except httpx.HTTPError as error:
            time.sleep(0.5)  # a crash shows a moment later
            raise ServerError(self._reason() if not self.running else "The connection to Mark broke.") from error
        finally:
            lines.close()
        reply.calls = [{**c, "id": c["id"] or f"call_{i}"} for i, c in sorted(calls.items())]
        return reply

    def _lines(self, body: dict) -> Iterator[dict]:
        """The pieces of one answer."""
        with self._client.stream("POST", "/v1/chat/completions", json=body) as response:
            if response.status_code != 200:
                raise ServerError(f"Mark refused the request: {response.read().decode('utf-8', 'replace')[:300]}")
            for line in response.iter_lines():
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                data = json.loads(line[6:])
                if error := data.get("error"):
                    raise ServerError(f"Mark reported a problem: {str(error.get('message', error))[:300]}")
                yield data

    def stop(self) -> None:
        if self._client:
            self._client.close()
        if self._leash:
            self._leash.end()
            self._leash.close()
        if self._process:
            try:
                self._process.wait(15)
            except subprocess.TimeoutExpired:
                log.warning("Mark does not end")
        self._client = self._leash = self._process = None


class FarServer(ModelServer):
    """Mark behind an address that the user chose: Ollama on this PC, or a service on the internet."""

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self._requests, self._blind = Requests(), False

    @property
    def running(self) -> bool:
        return self._client is not None

    def start(self, stop: threading.Event, patience: float = 300) -> float:
        begun = time.perf_counter()
        try:
            self._client = client(self._settings.coworker_address, 600)
            if near(self._settings):  # the first word loads the model, so that the wait belongs to the change and not to the work
                for _ in self._requests.lines(self._client, {"model": self._settings.coworker_name, "messages": [{"role": "user", "content": "Hi"}], "stream": True, "max_tokens": 1}):
                    if stop.is_set():
                        raise ServerError("Stopped.")
        except (OllamaError, httpx.HTTPError) as error:
            self.stop()
            raise ServerError(str(error) if isinstance(error, OllamaError) else "The server of Mark's model does not answer.") from error
        return time.perf_counter() - begun

    def _lines(self, body: dict) -> Iterator[dict]:
        body = {**{k: v for k, v in body.items() if k != "cache_prompt"}, "model": self._settings.coworker_name}
        while True:
            sent = {**body, "messages": [m if not isinstance(m.get("content"), list) else {**m, "content": "(A picture that you cannot see.)"} for m in body["messages"]]} if self._blind else body
            try:
                yield from self._requests.lines(self._client, sent)
                return
            except OllamaError as error:
                if self._blind or "image" not in str(error).lower() or not any(isinstance(m.get("content"), list) for m in body["messages"]):
                    raise ServerError(str(error)) from error
                self._blind = True  # a model without eyes: it goes on without the pictures

    def _reason(self) -> str:
        return "The connection to Mark's model broke."

    def stop(self) -> None:
        if not self._client:
            return
        if near(self._settings):  # Ollama would keep the graphics card for minutes
            try:
                self._client.post(self._settings.coworker_address.rstrip("/").removesuffix("/v1") + "/api/generate", json={"model": self._settings.coworker_name, "keep_alive": 0}, timeout=10)
            except httpx.HTTPError:
                pass
        self._client.close()
        self._client = None
