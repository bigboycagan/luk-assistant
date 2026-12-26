"""Microphone and speaker streams, joined by WebRTC echo cancellation.

The echo canceller hears what the speaker plays, so LUK does not mistake its own
voice for the user's. All of it runs in this process.
"""
import ctypes
import functools
import logging
import queue
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import sounddevice as sd
from livekit.rtc import AudioFrame
from livekit.rtc.apm import AudioProcessingModule

from app.audio.vad import BLOCK

log = logging.getLogger("luk")
MIC_RATE, OUT_RATE = 16000, 48000
MIC_FRAME, OUT_FRAME = MIC_RATE // 100, OUT_RATE // 100  # 10 ms, required by the canceller
RAW_FRAME = 3 * MIC_FRAME
QUIET = 10 * 100  # the speaker closes its stream after 10 s of silence: it costs nothing then, and the PC may sleep


def _prepare() -> None:
    if sys.platform == "win32":
        ctypes.windll.ole32.CoInitializeEx(None, 0)
    sd._terminate()  # start again on this thread, which owns every stream from now on
    sd._initialize()


_owner = ThreadPoolExecutor(1, "ports", initializer=_prepare)


def on_ports(work: Callable) -> Callable:
    """Run on the one thread that owns PortAudio. Windows sound needs COM, which belongs to a thread, and
    PortAudio itself must not be opened and closed from several threads."""

    @functools.wraps(work)
    def run(*args):
        if threading.current_thread().name.startswith("ports"):
            return work(*args)
        return _owner.submit(work, *args).result()

    return run


class AudioError(RuntimeError):
    """Says in plain words why there is no sound or no microphone."""


@on_ports
def refresh() -> None:
    """Make PortAudio notice devices that came or went. All streams must be closed."""
    sd._terminate()
    sd._initialize()


def connected() -> tuple:
    """The microphones and speakers Windows can use now, and its default ones. Asks Windows itself, so open streams do not matter."""
    if sys.platform != "win32":
        return ()
    from comtypes import COMError, CoInitialize
    from pycaw.pycaw import AudioUtilities

    CoInitialize()
    devices, found = AudioUtilities.GetDeviceEnumerator(), []
    for flow in (0, 1):  # speakers, microphones
        try:
            active = devices.EnumAudioEndpoints(flow, 1)
            found.append(tuple(sorted(active.Item(i).GetId() for i in range(active.GetCount()))))
            found.append(devices.GetDefaultAudioEndpoint(flow, 0).GetId())
        except COMError:  # there is none
            found.append("")
    return tuple(found)


def microphone_allowed() -> bool:
    """False if Windows privacy settings keep desktop programs away from the microphone."""
    import winreg

    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for path in (base, base + r"\NonPackaged"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                if winreg.QueryValueEx(key, "Value")[0] == "Deny":
                    return False
        except OSError:
            continue
    return True


def _default(kind: str) -> int | None:
    """Prefer WASAPI on Windows, for lower latency than the MME default."""
    if sys.platform == "win32":
        for api in sd.query_hostapis():
            if "WASAPI" in api["name"] and api[f"default_{kind}_device"] >= 0:
                return api[f"default_{kind}_device"]
    return None


def _extra(device: int | None, raw: bool = False):
    if device is not None and "WASAPI" in sd.query_hostapis(sd.query_devices(device)["hostapi"])["name"]:
        settings = sd.WasapiSettings(auto_convert=True)
        if raw:  # sounddevice has no public option for this yet
            settings._streaminfo.streamOption = sd._lib.eStreamOptionRaw
        return settings
    return None


class EchoCanceller:
    def __init__(self):
        self._apm = AudioProcessingModule(echo_cancellation=True, noise_suppression=True, high_pass_filter=True)

    def played(self, frame: np.ndarray) -> None:
        self._apm.process_reverse_stream(self._wrap(frame, OUT_RATE))

    def heard(self, frame: np.ndarray, delay_ms: int) -> np.ndarray:
        wrapped = self._wrap(frame, MIC_RATE)
        self._apm.set_stream_delay_ms(delay_ms)
        self._apm.process_stream(wrapped)
        return np.frombuffer(wrapped.data, np.int16).astype(np.float32) / 32768

    @staticmethod
    def _wrap(frame: np.ndarray, rate: int) -> AudioFrame:
        pcm = (np.clip(frame, -1, 1) * 32767).astype(np.int16)
        return AudioFrame(bytearray(pcm.tobytes()), rate, 1, len(pcm))


class Speaker:
    """Plays queued mono audio. stop() takes effect within one 10 ms frame."""

    def __init__(self, canceller: EchoCanceller | None = None, device: int | None = None, volume: float = 1.0):
        self._canceller, self.volume = canceller, volume
        self._lock = threading.Lock()
        self._pending: list[np.ndarray] = []
        self._offset = 0
        self.queued = self.played = 0  # samples since the last stop()
        self.level = 0.0
        self._music: list[np.ndarray] = []
        self._music_offset = self.music_ahead = 0  # samples still to play
        self._music_gain, self._music_goal = 1.0, 1.0
        self._called = 0.0
        self._device, self._stream, self._silent = device, None, 0
        self.latency = 0.05

    def _ready(self) -> None:
        self._silent = 0
        if not (self._stream and self._stream.active):
            self._wake()

    @on_ports
    def _wake(self) -> None:
        """Open the stream, or start it again after a silence."""
        self._silent = 0
        if self._stream and self._stream.active:
            return
        try:
            if self._stream:
                self._stream.stop()  # needed after the callback has ended the stream
            else:
                device = self._device if self._device is not None else _default("output")
                self._stream = sd.OutputStream(
                    samplerate=OUT_RATE, channels=2, blocksize=OUT_FRAME, dtype="float32",
                    device=device, callback=self._callback, extra_settings=_extra(device),
                )
                self.latency = float(self._stream.latency)
            self._stream.start()
        except sd.PortAudioError as error:
            self._drop()
            raise AudioError("Windows gives me no speaker to talk through.") from error

    def _drop(self) -> None:
        stream, self._stream = self._stream, None
        if stream:
            try:
                stream.close()
            except sd.PortAudioError:
                pass  # the device is gone

    @property
    def lost(self) -> bool:
        """Something waits to be played, but the device has stopped asking for sound."""
        return self.busy and time.monotonic() - self._called > 2

    @property
    def busy(self) -> bool:
        return self.played < self.queued

    def play(self, audio: np.ndarray, rate: int) -> int:
        """Queue audio and return the sample position at which it ends."""
        if rate != OUT_RATE:
            positions = np.arange(0, len(audio), rate / OUT_RATE)
            audio = np.interp(positions, np.arange(len(audio)), audio).astype(np.float32)
        with self._lock:
            self._pending.append(audio)
            self.queued += len(audio)
            end = self.queued
        self._called = time.monotonic()
        self._ready()
        return end

    def stop(self) -> None:
        with self._lock:
            self._pending.clear()
            self._offset = self.queued = self.played = 0

    def add_music(self, audio: np.ndarray) -> None:
        """Queue stereo audio at 48 kHz, mixed under LUK's voice."""
        with self._lock:
            self._music.append(audio)
            self.music_ahead += len(audio)
        self._ready()

    def stop_music(self) -> None:
        with self._lock:
            self._music.clear()
            self._music_offset = self.music_ahead = 0

    def duck(self, on: bool) -> None:
        """Lower the music while the user speaks to LUK."""
        self._music_goal = 0.15 if on else 1.0

    @on_ports
    def close(self) -> None:
        self._drop()

    def _next_music(self, count: int) -> np.ndarray:
        out = np.zeros((count, 2), np.float32)
        filled = 0
        with self._lock:
            while filled < count and self._music:
                head = self._music[0]
                take = min(count - filled, len(head) - self._music_offset)
                out[filled : filled + take] = head[self._music_offset : self._music_offset + take]
                filled += take
                self._music_offset += take
                if self._music_offset >= len(head):
                    self._music.pop(0)
                    self._music_offset = 0
            self.music_ahead -= filled
        previous, self._music_gain = self._music_gain, self._music_gain + (self._music_goal - self._music_gain) * 0.04
        return out * np.linspace(previous, self._music_gain, count, dtype=np.float32)[:, None]

    def _next(self, count: int) -> np.ndarray:
        out = np.zeros(count, np.float32)
        filled = 0
        with self._lock:
            while filled < count and self._pending:
                head = self._pending[0]
                take = min(count - filled, len(head) - self._offset)
                out[filled : filled + take] = head[self._offset : self._offset + take]
                filled += take
                self._offset += take
                if self._offset >= len(head):
                    self._pending.pop(0)
                    self._offset = 0
            self.played += filled
        return out * self.volume

    def _callback(self, outdata, frames, _time, _status) -> None:
        self._called = time.monotonic()
        idle = not self._pending and not self._music
        self._silent = self._silent + 1 if idle else 0
        if self._silent > QUIET:
            outdata[:] = 0
            self.level = 0.0
            raise sd.CallbackStop
        audio = self._next(frames)
        self.level = float(np.sqrt(np.mean(audio**2)))
        if self._music:
            outdata[:] = np.clip(audio[:, None] + self._next_music(frames) * self.volume, -1, 1)
            audio = outdata.mean(axis=1)
        else:
            outdata[:] = audio[:, None]
        if self._canceller:
            for start in range(0, frames - OUT_FRAME + 1, OUT_FRAME):
                self._canceller.played(audio[start : start + OUT_FRAME])


class Microphone:
    """Puts 32 ms blocks at 16 kHz on self.blocks: (echo-cancelled, unfiltered).

    unfiltered holds the raw audio since the last block, one array for each microphone of the PC.

    Windows filters out whatever is not speech, claps included. A second stream in raw mode
    skips that filter, so claps come from there and speech from the normal stream. Every microphone
    is used for claps, because a headset removes them itself and a laptop's own microphone does not."""

    def __init__(self, canceller: EchoCanceller | None = None, device: int | None = None, speaker_latency: float = 0.0):
        self.blocks: queue.Queue[tuple[np.ndarray, list[np.ndarray]]] = queue.Queue(maxsize=200)
        self.level = 0.0
        self.loudest = 0.0  # raw level, to notice a microphone that sends nothing
        self._canceller = canceller
        self._device, self.name = device, ""
        self._called = 0.0
        self._speaker_latency = speaker_latency
        self._rest = np.zeros(0, np.float32)
        self._unfiltered: list[deque[np.ndarray]] = []
        self._stream: sd.InputStream | None = None
        self._raw_streams: list[sd.InputStream] = []

    @property
    def active(self) -> bool:
        return self._stream is not None

    @property
    def lost(self) -> bool:
        """The stream is open, but the device sends nothing any more."""
        return self.active and time.monotonic() - self._called > 3

    @on_ports
    def start(self) -> None:
        if self._stream:
            return
        if not microphone_allowed():
            raise AudioError("Windows keeps LUK away from the microphone. Turn on microphone access for desktop apps in the privacy settings.")
        device = self._device if self._device is not None else _default("input")
        try:
            self.name = sd.query_devices(device, "input")["name"]
            stream = sd.InputStream(
                samplerate=MIC_RATE, channels=1, blocksize=MIC_FRAME, dtype="float32",
                device=device, callback=self._callback, extra_settings=_extra(device),
            )
            self._open_raw()
            self._delay_ms = int(1000 * (float(stream.latency) + self._speaker_latency))
            self._called = time.monotonic()
            stream.start()
        except (sd.PortAudioError, ValueError) as error:
            self.name = ""
            raise AudioError("I can't find a working microphone.") from error
        self._stream = stream
        log.info("microphone: %s, and %d unfiltered", self.name, len(self._raw_streams))

    @on_ports
    def stop(self) -> None:
        """Close the device, so Windows also shows the microphone as off."""
        stream, self._stream = self._stream, None
        for each in [stream, *self._raw_streams]:
            try:
                if each:
                    each.close()
            except sd.PortAudioError:
                pass  # the device is gone
        self._raw_streams = []
        self.level = 0.0

    def _open_raw(self) -> None:
        self._unfiltered = []
        for index, device in enumerate(sd.query_devices()):
            api = sd.query_hostapis(device["hostapi"])["name"]
            if not device["max_input_channels"] or "WASAPI" not in api or "stereo" in device["name"].lower():
                continue  # "Stereo Mix" would hear the PC's own sound
            heard: deque[np.ndarray] = deque(maxlen=100)  # 1 s
            try:
                stream = sd.InputStream(
                    samplerate=MIC_RATE, channels=1, blocksize=RAW_FRAME, dtype="float32", device=index,
                    callback=lambda data, *_, q=heard: q.append(data[:, 0].copy()), extra_settings=_extra(index, raw=True),
                )
                stream.start()
            except sd.PortAudioError as error:
                log.warning("no unfiltered sound from %s: %s", device["name"], error)
                continue
            self._raw_streams.append(stream)
            self._unfiltered.append(heard)
        if not self._raw_streams:  # claps then have to come through the filter
            self._unfiltered = [deque(maxlen=100)]

    def _callback(self, indata, frames, _time, _status) -> None:
        self._called = time.monotonic()
        raw = indata[:, 0].copy()
        audio = raw
        if not self._raw_streams:
            self._unfiltered[0].append(raw)
        if self._canceller and frames == MIC_FRAME:
            audio = self._canceller.heard(raw, self._delay_ms)
        self.level = float(np.sqrt(np.mean(audio**2)))
        self._rest = np.concatenate([self._rest, audio])
        while len(self._rest) >= BLOCK:
            block, self._rest = self._rest[:BLOCK], self._rest[BLOCK:]
            unfiltered = [np.concatenate([np.zeros(0, np.float32), *(q.popleft() for _ in range(len(q)))]) for q in self._unfiltered]
            self.loudest = max([self.loudest, *(float(np.sqrt(np.mean(u**2))) for u in unfiltered if len(u))])
            try:
                self.blocks.put_nowait((block, unfiltered))
            except queue.Full:
                pass
