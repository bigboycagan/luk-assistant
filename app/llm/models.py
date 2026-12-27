"""Which language model serves which agent: what fits this PC, what the user already has, and how a choice becomes settings.

The installer and LUK's own settings share this, so it needs nothing but httpx.
"""
import ctypes
import json
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import httpx

from app.llm.ollama import OllamaError, Stopped

OLLAMA = "http://127.0.0.1:11434"
CODER_CONTEXT = 32768
SERVICES = {"OpenAI": "https://api.openai.com/v1", "OpenRouter": "https://openrouter.ai/api/v1", "Groq": "https://api.groq.com/openai/v1", "LM Studio on this PC": "http://127.0.0.1:1234/v1"}


class PC(NamedTuple):
    card: str
    vram: float
    ram: float


class Pick(NamedTuple):
    """One recommendation."""

    model: str  # a name in Ollama, or "mark-35b" for the files that the installer fetches itself
    title: str
    size: float  # GB to download
    context: int
    layers: int  # on the graphics card. -1: Ollama decides
    why: str
    measured: bool = False


class Choice(NamedTuple):
    """What the user wants for one agent. source: "suggested", "own", "api", or "luk" for the model that LUK has."""

    source: str = "suggested"
    model: str = ""  # a name in Ollama or at the address, or the path of a .gguf file
    address: str = ""
    context: int = 0  # 0: the recommended one
    layers: int = -1


def look() -> PC:
    card, vram = "", 0.0
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW).stdout
        best = max((line.rsplit(",", 1) for line in out.strip().splitlines() if "," in line), key=lambda p: float(p[1]))
        card, vram = best[0].strip(), float(best[1]) / 1024
    except (OSError, ValueError, subprocess.SubprocessError):
        pass

    class Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in ("total", "free", "a", "b", "c", "d", "e"))]

    memory = Memory(length=ctypes.sizeof(Memory))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
    return PC(card, vram, memory.total / 1024**3)


def for_luk(pc: PC) -> Pick:
    """Measured on an 8 GB card, where the 9B leaves just enough room for hearing and voice. The rest is reckoned from the sizes."""
    if pc.vram >= 7.5:
        fits = pc.vram <= 11
        return Pick("qwen3.5:9b", "Qwen 3.5 9B", 6.6, 8192, 31 if fits else -1, "The best that an 8 GB card holds next to hearing and voice." if fits else "Quick on your card, with room to spare.", fits)
    if pc.vram >= 5.5:
        return Pick("qwen3.5:4b", "Qwen 3.5 4B", 3.4, 8192, -1, "Smaller, so that hearing and voice also fit on your card.")
    return Pick("qwen3.5:2b", "Qwen 3.5 2B", 2.7, 8192, -1, "The smallest that can still use tools. Without a stronger card it answers slowly.")


def for_mark(pc: PC) -> Pick | None:
    """None: this PC cannot hold the large model."""
    if pc.vram >= 7.5 and pc.ram >= 30:
        return Pick("mark-35b", "Qwen 4 35B", 39.3, CODER_CONTEXT, -1, "Built for this: it splits itself between the graphics card and the memory.", pc.vram <= 11)
    return None


def installed(url: str = OLLAMA) -> list[tuple[str, float]]:
    """The models that Ollama has, with their size in GB."""
    try:
        found = httpx.get(url + "/api/tags", timeout=4).json()["models"]
        return sorted((m["name"], m["size"] / 1e9) for m in found if not m["name"].startswith("luk-mark"))
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return []


def fetch(name: str, tell: Callable[[float, str], None], stop: threading.Event, url: str = OLLAMA) -> None:
    """Let Ollama download a model. A download that was cut off goes on where it stopped."""
    try:
        with httpx.stream("POST", url + "/api/pull", json={"model": name}, timeout=httpx.Timeout(300, connect=10)) as answer:
            for line in answer.iter_lines():
                if stop.is_set():
                    raise Stopped
                news = json.loads(line)
                if news.get("error"):
                    raise OllamaError(f"Ollama could not fetch {name}: {news['error']}")
                if news.get("total"):
                    done = news.get("completed", 0)
                    tell(done / news["total"], f"{done / 1e9:.1f} of {news['total'] / 1e9:.1f} GB")
    except httpx.HTTPError as error:
        raise OllamaError("Ollama does not answer. Start it from the start menu and try again.") from error


def stretch(name: str, context: int, layers: int = -1, url: str = OLLAMA) -> str:
    """The same model under a second name with room for code: the OpenAI format cannot say how much Ollama should keep in mind."""
    made = "luk-mark-" + "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")
    try:
        answer = httpx.post(url + "/api/create", json={"model": made, "from": name, "parameters": {"num_ctx": context, **({"num_gpu": layers} if layers >= 0 else {})}, "stream": False}, timeout=120)
    except httpx.HTTPError as error:
        raise OllamaError("Ollama does not answer. Start it from the start menu and try again.") from error
    if answer.status_code != 200:
        raise OllamaError(f"Ollama could not prepare {name} for Mark: {answer.text[:200]}")
    return made


def problem(role: str, choice: Choice, pc: PC) -> str:
    """What is missing in a choice, in words for the user, or ''."""
    from app.llm.api import fault

    if choice.source == "api":
        return fault(choice.address) or ("" if choice.model else "Choose a model.")
    if choice.source == "own" and not choice.model:
        return "Choose a model."
    if choice.source == "own" and choice.model.lower().endswith(".gguf") and (role != "mark" or not Path(choice.model).is_file()):
        return "This file is not there." if role == "mark" else "A file works for Mark only. Give LUK a model by its name in Ollama."
    if role == "mark" and choice.source == "suggested" and not for_mark(pc):
        return "The recommended model for Mark needs 32 GB of memory and an NVIDIA card with 8 GB."
    return ""


def pulls(choices: dict[str, Choice], pc: PC) -> list[str]:
    """The names that Ollama has to have."""
    luk = choices["luk"]
    names = [for_luk(pc).model] if luk.source == "suggested" else []
    names += [c.model for c in choices.values() if c.source == "own" and not c.model.lower().endswith(".gguf")]
    return list(dict.fromkeys(names))


def settings(choices: dict[str, Choice], pc: PC, url: str = OLLAMA) -> dict:
    """The choices as settings. Mark's entry may ask Ollama to prepare a model, which has to be there already."""
    luk, best, out = choices["luk"], for_luk(pc), {}
    if luk.source == "suggested":
        out = {"llm_address": "", "llm_model": best.model, "num_ctx": best.context, "num_gpu": best.layers}
    elif luk.source == "own":
        out = {"llm_address": "", "llm_model": luk.model, "num_ctx": luk.context or best.context, "num_gpu": luk.layers}
    else:
        out = {"llm_address": luk.address, "llm_model": luk.model}
    if focus := choices.get("focus"):
        out |= {"focus_address": focus.address if focus.source == "api" else "", "focus_model": focus.model if focus.source in ("own", "api") else ""}
    if mark := choices.get("mark"):
        if mark.source == "suggested":
            from app.configuration.settings import Settings

            out |= {"coworker_address": "", "coworker_name": "", **{n: getattr(Settings(), n) for n in ("coworker_model", "coworker_model_extra", "coworker_eyes", "coworker_context", "coworker_options")}}
        elif mark.source == "api" or mark.source == "luk" and luk.source == "api":
            use = mark if mark.source == "api" else luk
            out |= {"coworker_address": use.address, "coworker_name": use.model, "coworker_context": mark.context or CODER_CONTEXT}
        elif mark.source == "own" and mark.model.lower().endswith(".gguf"):
            out |= {"coworker_address": "", "coworker_name": "", "coworker_model": mark.model, "coworker_model_extra": "", "coworker_eyes": "", "coworker_context": mark.context or CODER_CONTEXT,
                    "coworker_options": ["-ngl", str(mark.layers)] if mark.layers >= 0 else ["--fit", "on"]}
        else:
            name = mark.model if mark.source == "own" else out["llm_model"]
            context = mark.context or CODER_CONTEXT
            out |= {"coworker_address": url + "/v1", "coworker_name": stretch(name, context, mark.layers, url), "coworker_context": context}
    return out


def choices(s) -> dict[str, Choice]:
    """What is chosen now, read back from the settings."""
    from app.configuration.settings import Settings

    pc = look()
    best = for_luk(pc)
    luk = Choice("api", s.llm_model, s.llm_address) if s.llm_address else Choice() if s.llm_model == best.model else Choice("own", s.llm_model, "", s.num_ctx, s.num_gpu)
    if s.coworker_address.startswith(OLLAMA):
        same = s.coworker_name == "luk-mark-" + "".join(c if c.isalnum() else "-" for c in s.llm_model.lower()).strip("-")
        mark = Choice("luk", context=s.coworker_context) if same else Choice("own", s.coworker_name, "", s.coworker_context)
    elif s.coworker_address:
        mark = Choice("api", s.coworker_name, s.coworker_address, s.coworker_context)
    else:
        mark = Choice() if s.coworker_model == Settings().coworker_model else Choice("own", s.coworker_model, "", s.coworker_context)
    focus = Choice("api", s.focus_model, s.focus_address) if s.focus_address else Choice("own", s.focus_model) if s.focus_model else Choice("luk")
    return {"luk": luk, "mark": mark, "focus": focus}
