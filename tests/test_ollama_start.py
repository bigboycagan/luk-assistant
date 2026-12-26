"""LUK waits for an Ollama that starts late or loads slowly."""
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

from app.llm.ollama import OllamaChat, OllamaError

PORT = 18434


def chat():
    llm = OllamaChat(f"http://127.0.0.1:{PORT}", "m", 4096, 31, 0.6, 100)
    llm._client.timeout = httpx.Timeout(1, connect=1)  # shorter than the load below
    return llm


def test_late_and_slow_ollama():
    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            time.sleep(3)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *_): ...

    servers = []

    def start():
        time.sleep(3)
        servers.append(HTTPServer(("127.0.0.1", PORT), Slow))
        servers[0].serve_forever()

    threading.Thread(target=start, daemon=True).start()
    chat().warm_up("hello")
    servers[0].shutdown()
    servers[0].server_close()


def test_missing_ollama_says_so():
    with pytest.raises(OllamaError, match="not running"):
        chat().warm_up("hello", patience=1)
