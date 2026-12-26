"""Streaming chat with the local Ollama server."""
import json
import threading
import time
from collections.abc import Callable, Iterator

import httpx


class OllamaError(RuntimeError):
    pass


class OllamaChat:
    def __init__(self, url: str, model: str, num_ctx: int, num_gpu: int, temperature: float, max_tokens: int):
        self._client = httpx.Client(base_url=url, timeout=httpx.Timeout(120, connect=3))
        self._model = model
        # num_ctx and num_gpu have to be the same in every call: a change makes Ollama reload the model
        self._quiet: set[threading.Event] = set()  # stops the answers that nobody waits for
        self.idle: Callable[[], bool] = lambda: True  # the engine says when nobody is talking
        self._options = {"num_ctx": num_ctx, "num_gpu": num_gpu, "temperature": temperature, "num_predict": max_tokens}

    def _body(self, messages: list[dict], **extra) -> dict:
        return {"model": self._model, "messages": messages, "think": False, "keep_alive": -1,
                "options": self._options, **extra}

    def warm_up(self, system: str, patience: float = 180) -> None:
        """Load the model and cache the system prompt. Just after Windows starts, Ollama may need
        up to patience seconds to appear, and reading the model from disk can take minutes."""
        body = self._body([{"role": "system", "content": system}, {"role": "user", "content": "Hi"}], stream=False)
        body["options"] = {**self._options, "num_predict": 1}
        deadline = time.monotonic() + patience
        while True:
            try:
                response = self._client.post("/api/chat", json=body, timeout=httpx.Timeout(900, connect=3))
                break
            except (httpx.ConnectError, httpx.ConnectTimeout) as error:
                if time.monotonic() > deadline:
                    raise OllamaError("Ollama is not running. Start it and open LUK again.") from error
                time.sleep(1)
            except httpx.TimeoutException as error:
                raise OllamaError("Qwen did not load within 15 minutes. Restart Ollama and open LUK again.") from error
        if response.status_code == 404:
            raise OllamaError(f"Ollama has no model named {self._model}. Check llm_model in settings.json.")
        response.raise_for_status()

    def stream(self, messages: list[dict]) -> Iterator[str]:
        """Yield text as it is generated. Closing the generator stops the model."""
        with self._client.stream("POST", "/api/chat", json=self._body(messages, stream=True)) as response:
            if response.status_code != 200:
                raise OllamaError(response.read().decode("utf-8", "replace"))
            for line in response.iter_lines():
                data = json.loads(line)
                if data.get("error"):
                    raise OllamaError(data["error"])
                if text := data.get("message", {}).get("content"):
                    yield text

    def choose_tool(self, messages: list[dict], tools: list[dict]) -> tuple[list[tuple[str, dict]], str]:
        """Return the tool calls the model wants, or its answer in words. It runs nothing itself."""
        response = self._client.post("/api/chat", json=self._body(messages, tools=tools, stream=False))
        if response.status_code != 200:
            raise OllamaError(response.text)
        message = response.json()["message"]
        calls = [(c["function"]["name"], c["function"].get("arguments") or {}) for c in message.get("tool_calls") or []]
        return calls, message.get("content", "")

    def ask(self, question: str, image: str | None = None, limit: int = 200) -> str:
        """One short answer outside the conversation. image is a base64 PNG."""
        message = {"role": "user", "content": question, **({"images": [image]} if image else {})}
        return self._answer([message], limit, 0.0)

    def write(self, rules: str, request: str, limit: int = 5000) -> str:
        """A long answer, such as a program."""
        return self._answer([{"role": "system", "content": rules}, {"role": "user", "content": request}], limit, 0.2)

    def reflect(self, rules: str, text: str, schema: dict) -> str:
        """Work for a quiet moment. Returns '' as soon as give_way() is called."""
        return self._aside(rules, text, 300, schema)

    def think(self, rules: str, text: str, limit: int, schema: dict | None, cancelled: threading.Event) -> str:
        """Long work in the background. It gives way whenever the user speaks, and begins again afterwards."""
        while not cancelled.is_set():
            quiet = 0.0
            while quiet < 1.5 and not cancelled.wait(0.25):  # a pause between two sentences is not the end of a conversation
                quiet = quiet + 0.25 if self.idle() else 0.0
            if not cancelled.is_set() and (answer := self._aside(rules, text, limit, schema)):
                return answer
        return ""

    def _aside(self, rules: str, text: str, limit: int, schema: dict | None) -> str:
        stop = threading.Event()
        self._quiet.add(stop)
        try:
            extra = {"format": schema} if schema else {}
            return self._answer([{"role": "system", "content": rules}, {"role": "user", "content": text}], limit, 0.0, stop, **extra)
        finally:
            self._quiet.discard(stop)

    def give_way(self) -> None:
        """The user speaks, so Qwen has to be free."""
        for stop in list(self._quiet):
            stop.set()

    def _answer(self, messages: list[dict], limit: int, temperature: float, stop: threading.Event | None = None, **extra) -> str:
        body = self._body(messages, stream=True, **extra)
        body["options"] = {**self._options, "num_predict": limit, "temperature": temperature}
        text = ""
        with self._client.stream("POST", "/api/chat", json=body, timeout=httpx.Timeout(400, connect=3)) as response:
            if response.status_code != 200:
                raise OllamaError(response.read().decode("utf-8", "replace"))
            for line in response.iter_lines():
                if stop and stop.is_set():
                    return ""  # closing the connection stops the model
                data = json.loads(line)
                if data.get("error"):
                    raise OllamaError(data["error"])
                text += data.get("message", {}).get("content", "")
        return text.strip()

    def unload(self) -> None:
        """Free the GPU memory now. The next request loads the model again, which takes 10 to 20 s."""
        self._client.post("/api/generate", json={"model": self._model, "keep_alive": 0}, timeout=30)

    def release(self) -> None:
        """Let Ollama unload the model five minutes after LUK closes."""
        try:
            self._client.post("/api/generate", json={"model": self._model, "keep_alive": "5m", "options": self._options}, timeout=3)
        except httpx.HTTPError:
            pass
        self._client.close()
