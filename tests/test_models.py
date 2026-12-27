"""Which model serves which agent, and models behind an address."""
import http.server
import json
import threading

import pytest

from app.configuration.settings import Settings
from app.llm import api, models
from app.llm.models import PC, Choice
from app.llm.ollama import OllamaError

BIG, SMALL, NONE = PC("RTX 4060", 8, 32), PC("RTX 3050", 6, 16), PC("", 0, 8)


def test_the_recommendation_follows_the_pc():
    assert models.for_luk(BIG).model == "qwen3.5:9b" and models.for_luk(BIG).layers == 31
    assert models.for_luk(SMALL).model == "qwen3.5:4b" and models.for_luk(NONE).model == "qwen3.5:2b"
    assert models.for_mark(BIG).model == "mark-35b" and not models.for_mark(SMALL) and not models.for_mark(PC("x", 24, 16))


def test_choices_become_settings(monkeypatch):
    monkeypatch.setattr(models, "stretch", lambda name, context, layers=-1, url="": f"made of {name} with {context}")
    plain = models.settings({"luk": Choice(), "mark": Choice()}, BIG)
    assert plain["llm_model"] == "qwen3.5:9b" and plain["coworker_model"] == Settings().coworker_model and not plain["coworker_address"]
    shared = models.settings({"luk": Choice("own", "mine:7b"), "mark": Choice("luk"), "focus": Choice("luk")}, BIG)
    assert shared["coworker_name"] == "made of mine:7b with 32768" and shared["focus_model"] == "" and shared["num_ctx"] == 8192
    far = models.settings({"luk": Choice("api", "big", "https://a.example/v1"), "mark": Choice("luk")}, BIG)
    assert far["llm_address"] == far["coworker_address"] == "https://a.example/v1" and far["coworker_name"] == "big"
    file = models.settings({"luk": Choice(), "mark": Choice("own", "C:/m.gguf")}, BIG)
    assert file["coworker_model"] == "C:/m.gguf" and not file["coworker_model_extra"] and not file["coworker_eyes"]


def test_the_settings_are_read_back_as_choices(monkeypatch):
    monkeypatch.setattr(models, "look", lambda: BIG)
    for luk, mark in ((Choice(), Choice()), (Choice("api", "big", "https://a.example/v1"), Choice("api", "code", "https://b.example/v1", 32768))):
        s = Settings()
        for name, value in models.settings({"luk": luk, "mark": mark}, BIG).items():
            assert hasattr(s, name)
            setattr(s, name, value)
        now = models.choices(s)
        assert now["luk"] == luk and now["mark"][:3] == mark[:3] and now["focus"].source == "luk"


def test_what_is_missing_is_said():
    assert models.problem("luk", Choice("own"), BIG) and models.problem("luk", Choice("own", "C:/m.gguf"), BIG) and models.problem("mark", Choice(), SMALL)
    assert "https" in models.problem("luk", Choice("api", "m", "http://far.example/v1"), BIG)
    assert not models.problem("luk", Choice("api", "m", "http://127.0.0.1:1234/v1"), BIG) and not models.problem("mark", Choice("luk"), SMALL)
    assert models.pulls({"luk": Choice(), "mark": Choice("own", "coder:7b"), "focus": Choice("own", "coder:7b")}, BIG) == ["qwen3.5:9b", "coder:7b"]


@pytest.fixture
def server(monkeypatch):
    """A picky service: it wants another name for the limit and does not know reasoning_effort."""
    seen = []

    class Service(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.headers.get("Authorization"), body))
            wrong = next((k for k in ("max_tokens", "reasoning_effort") if k in body), "")
            if wrong or body["model"] == "broke":
                text = {"max_tokens": "Use 'max_completion_tokens' instead.", "reasoning_effort": "Unknown parameter: reasoning_effort"}.get(wrong, "insufficient_quota")
                data = json.dumps({"error": {"message": text}}).encode()
                self.send_response(400 if wrong else 429)
            else:
                pieces = [{"choices": [{"delta": {"content": "Good "}}]}, {"choices": [{"delta": {"content": "evening."}}]}]
                if body.get("tools"):
                    pieces = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "open_app", "arguments": '{"name": '}}]}}]},
                              {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"Notepad"}'}}]}, "finish_reason": "tool_calls"}]}]
                data = "".join(f"data: {json.dumps(p)}\n\n" for p in pieces).encode() + b"data: [DONE]\n\n"
                self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    monkeypatch.setattr(api, "key_for", lambda address: "secret")
    yield f"http://127.0.0.1:{web.server_port}/v1", seen
    web.shutdown()


def test_luk_talks_through_an_address(server):
    address, seen = server
    chat = api.ApiChat(address, "m", 0.3, 50)
    assert "".join(chat.stream([{"role": "user", "content": "Hi"}])) == "Good evening."
    assert seen[-1][0] == "Bearer secret" and "max_completion_tokens" in seen[-1][1] and "reasoning_effort" not in seen[-1][1]
    before = len(seen)
    assert chat.choose_tool([{"role": "user", "content": "Open Notepad"}], [{"type": "function"}]) == ([("open_app", {"name": "Notepad"})], "")
    assert len(seen) == before + 1  # it has learned what this service does not take
    with pytest.raises(OllamaError, match="credit"):
        list(api.ApiChat(address, "broke", 0.3, 50).stream([{"role": "user", "content": "Hi"}]))


def test_the_history_is_told_in_the_other_form():
    told = api.translate([{"role": "tool", "content": "lost"}, {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "a", "arguments": {"x": 1}}}, {"function": {"name": "b", "arguments": {}}}]},
                          {"role": "tool", "content": "one"}, {"role": "tool", "content": "two"}, {"role": "user", "content": "see", "images": ["QQ=="]}])
    assert [m["role"] for m in told] == ["assistant", "tool", "tool", "user"]
    assert [told[1]["tool_call_id"], told[2]["tool_call_id"]] == [c["id"] for c in told[0]["tool_calls"]]
    assert told[3]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,QQ")


def test_mark_works_behind_an_address(server):
    from app.coworker.server import FarServer, installed, near

    address, seen = server
    s = Settings(coworker_address=address, coworker_name="m")
    assert installed(s) and near(s) and not near(Settings(coworker_address="https://a.example/v1"))
    mark = FarServer(s)
    mark.start(threading.Event())
    reply = mark.chat([{"role": "user", "content": "Go"}], [{"type": "function"}], "low", threading.Event())
    assert reply.calls[0]["name"] == "open_app" and reply.calls[0]["arguments"] == '{"name": "Notepad"}' and seen[-1][1]["model"] == "m" and "cache_prompt" not in seen[-1][1]
    mark.stop()
    assert not mark.running


def test_a_key_never_reaches_a_file_or_another_server(tmp_path):
    from app.security import vault

    try:
        vault.keep("https://luk-test.example/v1", "k-123")
        assert vault.key("https://luk-test.example/v2") == "k-123" and vault.key("https://other.example/v1") == ""
    finally:
        vault.keep("https://luk-test.example/v1", "")
    assert vault.key("https://luk-test.example/v1") == ""
