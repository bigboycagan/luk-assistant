"""What the installer does, without any window: look at the PC, fetch from the makers, and set LUK up. Every step can be repeated.

Nothing of others is inside the installer. Files that it fetches itself have a known checksum, and a download that was cut off goes on
where it stopped.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import httpx

from app.llm import models

GB = 1024**3
QUIET = subprocess.CREATE_NO_WINDOW
# Measured on a laptop with an RTX 4060 (8 GB), 32 GB of memory and Windows 11. The lower limits are estimates.
NEEDS = {"talk": {"vram": 6, "ram": 16}, "code": {"vram": 8, "ram": 32}}
FINE = {"talk": {"vram": 8, "ram": 16}, "code": {"vram": 8, "ram": 32}}
_MARK = "https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/5b8788d17dd22efd7ba0b78c05ac2d02ce35a121/"
_LLAMA = "https://github.com/ggml-org/llama.cpp/releases/download/b13723/"


class File(NamedTuple):
    url: str
    size: int
    sha256: str


UV = File("https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip", 15809813, "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f")
OLLAMA = File("https://github.com/ollama/ollama/releases/download/v0.40.26/OllamaSetup.exe", 2109369192, "c9863bd8abebee1edc956b10513ee80e553e8a9e23c23b3b2ba342e9d4ffcd66")
WAKE = File("https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2", 17626723, "")
MARK = {
    "qwen4-35b-00001-of-00002.gguf": File(_MARK + "Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf", 16613949728, "4177fa7433d4f4d98a079d2520ae85316151ed883b2a2f2fd1ab05d18c2d73c6"),
    "qwen4-35b-00002-of-00002.gguf": File(_MARK + "ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf", 21760487616, "537fac733dd303202d4d13e517fd27eb0726b4e6452a45ae6540fa5db067ba0e"),
    "mmproj.gguf": File(_MARK + "mmproj-Qwen4-35B-A3B-BF16.gguf", 902822048, "93d26db1c905ea7fe0635cd85ff7622c477b94dc5d6fbe3f9926a14ad123d69a"),
}
RUNNER = [File(_LLAMA + "llama-b13723-bin-win-cuda-12.4-x64.zip", 0, "326a25197fef186d8bd1fe875dddba719326ab26da501a35f3860a746b0b5862"),
          File(_LLAMA + "cudart-llama-bin-win-cuda-12.4-x64.zip", 0, "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6")]


class Stopped(Exception):
    """The user closed the installer."""


class Trouble(Exception):
    """Something the user can read and act on."""


def room(folder: Path) -> float:
    """Free GB on the disk that the folder is on, or will be."""
    while not folder.exists():
        folder = folder.parent
    return shutil.disk_usage(folder).free / GB


def disk(choices: dict[str, models.Choice], pc: models.PC) -> float:
    """GB that have to be free: the program with its libraries and voices, and the models that we recommend."""
    mark = choices.get("mark")
    return 24 + (models.for_luk(pc).size if choices["luk"].source == "suggested" else 0) + (44 if mark and mark.source == "suggested" else 0)


def verdict(pc: models.PC, kind: str) -> tuple[str, str]:
    """("good" | "tight", why). Cards and memory report a little less than what is printed on them, hence the tolerance."""
    if kind == "code" and not models.for_mark(pc):
        return "tight", "This PC is too small for the large model. Mark can use a smaller one or an API."
    need, fine = NEEDS[kind], FINE[kind]
    if pc.vram < need["vram"] * 0.94:
        have = f"Yours has {pc.vram:.0f} GB." if pc.card else "None was found, so replies would be slow."
        return "tight", f"Made for an NVIDIA card with {need['vram']} GB. {have}"
    if pc.ram < need["ram"] * 0.94:
        return "tight", f"Made for {need['ram']} GB of memory. You have {pc.ram:.0f} GB."
    if pc.vram < fine["vram"] * 0.94:
        return "tight", f"Should run, but it was only tested with {fine['vram']} GB of graphics memory."
    return "good", "Your PC is ready for this."


class Setup:
    def __init__(self, folder: Path, choices: dict[str, models.Choice], source: Path, tell: Callable[[str, float, str], None]):
        """source holds the program's files. tell(step, share or -1, detail) reports."""
        self.folder, self.choices, self.source, self.tell = folder, choices, source, tell
        self.stop = threading.Event()
        self._child: subprocess.Popen | None = None
        self._cache = folder / "download"
        self.pc = models.look()

    def steps(self) -> list[tuple[str, Callable[[], None]]]:
        mark, names = self.choices.get("mark"), models.pulls(self.choices, self.pc)
        steps = [("LUK itself", self.program), ("Python and libraries", self.libraries)]
        if names:
            steps += [("Ollama", self.ollama), ("The language model" if len(names) == 1 else "The language models", self.model)]
        steps.append(("Hearing and voice", self.senses))
        if mark and (mark.source == "suggested" or mark.source == "own" and mark.model.lower().endswith(".gguf")):
            steps.append(("Mark\u2019s engine", self.runner))
        if mark and mark.source == "suggested":
            steps.append(("Mark, the coding model", self.mark))
        return [*steps, ("Finishing", self.finish)]

    def run(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        for name, step in self.steps():
            self._name = name
            self.tell(name, -1, "")
            step()

    def cancel(self) -> None:
        self.stop.set()
        if self._child and self._child.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self._child.pid)], capture_output=True, creationflags=QUIET)

    # The steps

    def program(self) -> None:
        for part in ("app", "docs"):
            if (self.source / part).is_dir():
                shutil.copytree(self.source / part, self.folder / part, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        for part in ("requirements.txt", "README.md", "LICENSE", "THIRD_PARTY.md"):
            if (self.source / part).is_file():
                shutil.copy2(self.source / part, self.folder / part)
        settings = self.folder / "settings.json"
        if not settings.exists():
            chosen = {}
            if not self.pc.card:
                chosen = {"whisper_device": "cpu", "whisper_compute": "int8", "tts_device": "cpu"}
            settings.write_text(json.dumps(chosen, indent=2), encoding="utf-8")

    def libraries(self) -> None:
        uv = self.folder / "tools" / "uv.exe"
        if not uv.exists():
            with zipfile.ZipFile(self.fetch(UV, "uv.zip")) as pack:
                uv.parent.mkdir(parents=True, exist_ok=True)
                uv.write_bytes(pack.read("uv.exe"))
        python = self.folder / ".venv" / "Scripts" / "python.exe"
        env = {"UV_PYTHON_INSTALL_DIR": str(self.folder / "tools" / "python"), "UV_CACHE_DIR": str(self._cache / "uv"), "UV_LINK_MODE": "copy"}
        if not python.exists():
            self.call([uv, "venv", "--python", "3.12", "--managed-python", "--seed", self.folder / ".venv"], env)
        wheels = "cu126" if self.pc.card else "cpu"
        self.call([uv, "pip", "install", "--python", python, "torch", "--index-url", f"https://download.pytorch.org/whl/{wheels}"], env)
        self.call([uv, "pip", "install", "--python", python, "-r", self.folder / "requirements.txt"], env)

    def _ollama(self) -> str | None:
        home = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        return shutil.which("ollama") or (str(home) if home.exists() else None)

    def ollama(self) -> None:
        if not self._ollama():
            setup = self.fetch(OLLAMA, "OllamaSetup.exe")
            self.tell(self._name, -1, "Its own installer is running")
            self.call([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
            if not self._ollama():
                raise Trouble("Ollama did not install. Install it from ollama.com, then press Try again.")
        if not self._answers():
            subprocess.Popen([self._ollama(), "serve"], creationflags=QUIET, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            until = time.monotonic() + 60
            while not self._answers():
                if time.monotonic() > until or self.stop.wait(1):
                    raise Trouble("Ollama does not answer. Start it from the start menu, then press Try again.")

    @staticmethod
    def _answers() -> bool:
        try:
            return httpx.get("http://127.0.0.1:11434/api/version", timeout=3).status_code == 200
        except httpx.HTTPError:
            return False

    def model(self) -> None:
        have = {name for name, _ in models.installed()}
        for name in models.pulls(self.choices, self.pc):
            if name not in have and f"{name}:latest" not in have:
                try:
                    models.fetch(name, lambda share, words, name=name: self.tell(self._name, share, f"{name}: {words}"), self.stop)
                except models.Stopped as stop:
                    raise Stopped from stop
                except models.OllamaError as error:
                    raise Trouble(str(error)) from error

    def senses(self) -> None:
        wake = self.folder / "models" / "kws"
        if not any(wake.glob("sherpa-onnx-kws-*/tokens.txt")):
            wake.mkdir(parents=True, exist_ok=True)
            with tarfile.open(self.fetch(WAKE, "wake.tar.bz2")) as pack:
                pack.extractall(wake, filter="data")
        self.call([self.folder / ".venv" / "Scripts" / "python.exe", self.folder / "app" / "setup.py"], cwd=self.folder)

    def runner(self) -> None:
        place = self.folder / "models" / "llama.cpp" / "bin"
        if (place / "llama-server.exe").exists() and (place / "cublas64_12.dll").exists():
            return
        place.mkdir(parents=True, exist_ok=True)
        for file in RUNNER:
            with zipfile.ZipFile(self.fetch(file, file.url.rsplit("/", 1)[1])) as pack:
                pack.extractall(place)

    def mark(self) -> None:
        for name, file in MARK.items():
            target = self.folder / "models" / "coder" / name
            if not (target.exists() and target.stat().st_size == file.size):
                target.parent.mkdir(parents=True, exist_ok=True)
                self.fetch(file, name).replace(target)

    def finish(self) -> None:
        file = self.folder / "settings.json"
        try:
            chosen = models.settings(self.choices, self.pc)
        except models.OllamaError as error:
            raise Trouble(str(error)) from error
        file.write_text(json.dumps({**json.loads(file.read_text(encoding="utf-8")), **chosen}, indent=2), encoding="utf-8")
        shutil.rmtree(self._cache, ignore_errors=True)

    # Helpers

    def fetch(self, file: File, name: str) -> Path:
        """Download, or go on with a download that was cut off, and check it."""
        self._cache.mkdir(parents=True, exist_ok=True)
        done, part = self._cache / name, self._cache / (name + ".part")
        if done.exists():
            return done
        for attempt in range(6):
            have = part.stat().st_size if part.exists() else 0
            try:
                if not file.size or have < file.size:
                    self._stream(file, part, have)
                break
            except httpx.HTTPError as error:
                if attempt == 5:
                    raise Trouble("The connection broke. Press Try again, and it goes on where it stopped.") from error
                if self.stop.wait(3 * (attempt + 1)):
                    raise Stopped from error
        if file.sha256:
            self.tell(self._name, -1, "Checking the download")
            seen = hashlib.sha256()
            with open(part, "rb") as whole:
                while piece := whole.read(8 << 20):
                    if self.stop.is_set():
                        raise Stopped
                    seen.update(piece)
            if seen.hexdigest() != file.sha256:
                part.unlink()
                raise Trouble("A download arrived damaged. Press Try again to fetch it anew.")
        part.replace(done)
        return done

    def _stream(self, file: File, part: Path, have: int) -> None:
        with httpx.stream("GET", file.url, headers={"Range": f"bytes={have}-"} if have else {}, follow_redirects=True, timeout=httpx.Timeout(60, connect=20)) as answer:
            if answer.status_code == 416:
                return  # nothing is missing any more
            if answer.status_code not in (200, 206):
                raise Trouble(f"{httpx.URL(file.url).host} answered with an error ({answer.status_code}). Try again later.")
            if answer.status_code == 200:
                have = 0  # it began anew
            total, begun, first, told = have + int(answer.headers.get("content-length", 0)), time.monotonic(), have, 0.0
            if shutil.disk_usage(part.parent).free < total - have + GB:
                raise Trouble(f"The disk is too full. This file needs {(total - have) / GB:.0f} GB.")
            with open(part, "ab" if have else "wb") as out:
                for piece in answer.iter_bytes(1 << 20):
                    if self.stop.is_set():
                        raise Stopped
                    out.write(piece)
                    have += len(piece)
                    if time.monotonic() - told > 0.2 and total:
                        told = time.monotonic()
                        pace = (have - first) / max(0.5, told - begun)
                        self.tell(self._name, have / total, f"{have / 1e9:.1f} of {total / 1e9:.1f} GB \u00b7 {left(total - have, pace)}")

    def call(self, command: list, env: dict | None = None, cwd: Path | None = None) -> None:
        """Run a program without a window. Its words go to install.log, and the last ones to the user."""
        if self.stop.is_set():
            raise Stopped
        clean = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME") and not k.startswith("_PYI")}
        with open(self.folder / "install.log", "a", encoding="utf-8") as log:
            log.write(f"\n> {' '.join(map(str, command))}\n")
            self._child = subprocess.Popen([str(c) for c in command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                           creationflags=QUIET, cwd=cwd or self.folder, env={**clean, "PYTHONUTF8": "1", **(env or {})})
            last = ""
            for line in self._child.stdout:
                log.write(line)
                if line.strip():
                    last = line.strip()
                    self.tell(self._name, -1, last[:90])
        if self._child.wait() and not self.stop.is_set():
            raise Trouble(f"This step failed: {last[:200]}\nThe details are in {self.folder / 'install.log'}")
        if self.stop.is_set():
            raise Stopped


def left(missing: float, pace: float) -> str:
    seconds = missing / max(1.0, pace)
    return f"about {seconds / 3600:.1f} hours left" if seconds > 5400 else f"about {max(1, round(seconds / 60))} min left"


def start(folder: Path) -> None:
    os.startfile(folder / "LUK.lnk")


if __name__ == "__main__":  # python -m installer.steps <folder> [code]: the same without a window, with the recommended models
    wanted = {"luk": models.Choice(), "focus": models.Choice("luk")} | ({"mark": models.Choice()} if "code" in sys.argv[2:] else {})
    setup = Setup(Path(sys.argv[1]).resolve(), wanted, Path(__file__).resolve().parents[1], lambda step, share, detail: print(f"{step}: {share:.0%} {detail}" if share >= 0 else f"{step}: {detail}", flush=True))
    print(setup.pc, f"{room(setup.folder):.0f} GB free, {disk(wanted, setup.pc):.0f} needed", verdict(setup.pc, "talk"), verdict(setup.pc, "code"))
    setup.run()
