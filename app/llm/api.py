"""A language model behind an OpenAI-compatible address: a service on the internet, or another program on this PC.

Used only if the user chose it. The key comes from the Windows Credential Manager, and goes to the address it was given for.
"""
import json
import re
import threading
from collections.abc import Iterator
from urllib.parse import urlparse

import httpx

from app.llm.ollama import OllamaChat, OllamaError
from app.security.vault import key as key_for

_LOCAL = {"127.0.0.1", "localhost", "::1"}


def is_local(address: str) -> bool:
    return urlparse(address).hostname in _LOCAL


def fault(address: str) -> str:
    """Why this address cannot be used, or ''."""
    parts = urlparse(address)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "This is not a web address."
    if parts.scheme == "http" and not is_local(address):
        return "The address has to begin with https, or anyone on the way could read your key."
    return ""


def client(address: str, seconds: float = 120) -> httpx.Client:
    if problem := fault(address):
        raise OllamaError(problem)
    key = key_for(address)
    return httpx.Client(base_url=address.rstrip("/") + "/", headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=httpx.Timeout(seconds, connect=8), follow_redirects=False)


def models(address: str, key: str = "") -> list[str]:
    """The names that the server offers. Raises OllamaError with words for the user."""
    try:
        with client(address, 15) as web:
            answer = web.get("models", headers={"Authorization": f"Bearer {key}"} if key else {})
        if answer.status_code != 200:
            raise OllamaError(explain(answer.status_code, answer.text))
        return sorted(str(m["id"]) for m in answer.json()["data"])
    except httpx.HTTPError as error:
        raise OllamaError("The server does not answer. Check the address.") from error
    except (ValueError, KeyError, TypeError) as error:
        raise OllamaError("This address does not speak the OpenAI format.") from error


def explain(status: int, text: str) -> str:
    if status in (401, 403):
        return "The language model's server refused the key. Check it in the settings, under Models."
    if status == 402 or "insufficient_quota" in text or "billing" in text:
        return "The account at the language model's server has no credit left."
    if status == 404:
        return "The language model's server does not know that model or address."
    if status == 429:
        return "The language model's server says that it gets too many requests. Try again in a moment."
    try:
        found = json.loads(text)
        found = found[0] if isinstance(found, list) else found
        said = str((found.get("error") or {}).get("message") or "") if isinstance(found.get("error"), dict) else str(found.get("error") or "")
    except (ValueError, AttributeError, IndexError):
        said = ""
    return f"The language model's server reported an error ({status}). {said[:200]}".strip()


class Requests:
    """Sends chat requests, and leaves out what a server does not know. Servers differ in the extras that they take."""

    def __init__(self):
        self._without: set[str] = set()
        self._most = "max_tokens"

    def lines(self, web: httpx.Client, body: dict) -> Iterator[dict]:
        """Yield the pieces of the answer. Raises OllamaError with words for the user."""
        for _ in range(6):
            sent = {(self._most if k == "max_tokens" else k): v for k, v in body.items() if k not in self._without}
            with web.stream("POST", "chat/completions", json=sent) as answer:
                if answer.status_code == 200:
                    for line in answer.iter_lines():
                        if line.startswith("data:") and (data := line[5:].strip()) not in ("", "[DONE]"):
                            piece = json.loads(data)
                            if piece.get("error"):
                                raise OllamaError(explain(500, data))
                            yield piece
                    return
                said = answer.read().decode("utf-8", "replace")
                if answer.status_code not in (400, 422) or not self._learn(said, body):
                    raise OllamaError(explain(answer.status_code, said))
        raise OllamaError("The language model's server does not take LUK's requests.")

    def _learn(self, said: str, body: dict) -> bool:
        if "max_completion_tokens" in said and self._most == "max_tokens":
            self._most = "max_completion_tokens"
            return True
        for extra in ("reasoning_effort", "stream_options", "temperature", "top_p", "response_format"):
            if extra in said and extra in body and extra not in self._without:
                self._without.add(extra)
                return True
        return False


def translate(messages: list[dict]) -> list[dict]:
    """Ollama's form of a conversation in OpenAI's form."""
    told, open_calls, count = [], [], 0
    for m in messages:
        if m.get("tool_calls"):
            calls = []
            for call in m["tool_calls"]:
                count += 1
                calls.append({"id": f"call_{count}", "type": "function", "function": {"name": call["function"]["name"], "arguments": json.dumps(call["function"].get("arguments") or {}, ensure_ascii=False)}})
            open_calls = [c["id"] for c in calls]
            told.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
        elif m["role"] == "tool":
            if open_calls:  # a result whose call has left the history would be refused
                told.append({"role": "tool", "tool_call_id": open_calls.pop(0), "content": m["content"]})
        elif m.get("images"):
            told.append({"role": m["role"], "content": [{"type": "text", "text": m["content"]}, *({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{i}"}} for i in m["images"])]})
        else:
            told.append({"role": m["role"], "content": m["content"]})
    return told


class ApiChat(OllamaChat):
    """LUK's mind behind an address. It has the same doors as OllamaChat, so nothing else has to know."""

    def __init__(self, address: str, model: str, temperature: float, max_tokens: int):
        super().__init__("http://127.0.0.1", model, 0, 0, temperature, max_tokens)
        self._client.close()
        self._client, self._requests = client(address), Requests()

    def _pieces(self, messages: list[dict], limit: int, temperature: float, stop: threading.Event | None = None, **extra) -> Iterator[dict]:
        body = {"model": self._model, "messages": translate(messages), "stream": True, "max_tokens": limit, "temperature": temperature, "reasoning_effort": "none", **extra}
        try:
            for piece in self._requests.lines(self._client, body):
                if stop and stop.is_set():
                    return
                for choice in piece.get("choices") or []:
                    yield choice.get("delta") or {}
        except httpx.HTTPError as error:
            raise OllamaError("The connection to the language model broke, sir.") from error

    def warm_up(self, system: str, patience: float = 180) -> None:
        """Nothing to load."""

    def step_aside(self) -> None:
        """It takes no room on the graphics card, so Mark can come without LUK leaving."""

    def come_back(self) -> None:
        self.away = False

    def unload(self) -> None:
        pass

    def release(self) -> None:
        self._client.close()

    def stream(self, messages: list[dict]) -> Iterator[str]:
        for delta in self._pieces(messages, self._options["num_predict"], self._options["temperature"]):
            if text := delta.get("content"):
                yield text

    def next_line(self, messages: list[dict], stop: threading.Event | None = None) -> str:
        line = ""
        for delta in self._pieces(messages, 400, 0.1, stop):
            line += delta.get("content") or ""
            if "\n" in line.lstrip():
                break
        return "" if stop and stop.is_set() else line.strip().split("\n")[0].strip()

    def choose_tool(self, messages: list[dict], tools: list[dict], stop: threading.Event | None = None) -> tuple[list[tuple[str, dict]], str]:
        found, words = {}, ""
        for delta in self._pieces(messages, max(1000, self._options["num_predict"]), self._options["temperature"], stop, tools=tools):
            words += delta.get("content") or ""
            for part in delta.get("tool_calls") or []:
                call = found.setdefault(part.get("index", len(found)), ["", ""])
                call[0] += (part.get("function") or {}).get("name") or ""
                call[1] += (part.get("function") or {}).get("arguments") or ""
        if stop and stop.is_set():
            return [], ""
        calls = []
        for _, (name, arguments) in sorted(found.items()):
            try:
                read = json.loads(arguments or "{}")
            except ValueError:
                continue
            if isinstance(read, dict):
                calls.append((name, read))
        return calls, words

    def _answer(self, messages: list[dict], limit: int, temperature: float, stop: threading.Event | None = None, **extra) -> str:
        if schema := extra.pop("format", None):  # said in words, because not every server can hold a model to a form
            messages = [{**messages[0], "content": f"{messages[0]['content']}\nReply with JSON only, in this form: {json.dumps(schema)}"}, *messages[1:]]
        text = "".join(d.get("content") or "" for d in self._pieces(messages, limit, temperature, stop))
        if stop and stop.is_set():
            return ""
        text = re.sub(r"^\s*<think>.*?</think>", "", text, flags=re.S).strip()
        return re.sub(r"^```(?:json)?\s*|\s*```$", "", text) if schema else text
