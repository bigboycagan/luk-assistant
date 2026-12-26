"""Play the user's own music files through LUK's speaker, so echo cancellation knows about them."""
import logging
import os
import re
import threading
from pathlib import Path

import av
import numpy as np

from app.tools.base import ToolError
from app.tools.files import AUDIO, Files

RATE = 48000
VOICE = -24.0  # dBFS, measured from Kokoro speech
_ANY = re.compile(r"((some|my|the|a|any)? ?(music|song|greeting song|tune)|something)?")


class Music:
    def __init__(self, speaker, files: Files, song: str | None):
        self._speaker, self._files, self.song = speaker, files, song
        self._stop = threading.Event()

    def play(self, path: str) -> str:
        if _ANY.fullmatch(path.strip().lower()):
            if not self.song:
                raise ToolError("You have not chosen a song yet. Pick one from the menu, or name a file.")
            target = self.song
        elif os.path.isabs(path) and Path(path).suffix.lower() in AUDIO:
            target = path
        elif hits := self._files.search(path, AUDIO):
            target = hits[0].path
        else:
            raise ToolError(f"I found no music file called {path}.")
        if not os.path.exists(target):
            raise ToolError(f"{Path(target).name} is no longer there.")
        self.stop()
        self._stop = threading.Event()
        threading.Thread(target=self._decode, args=(target, self._stop), name="music", daemon=True).start()
        return f"Playing {Path(target).stem}."

    @property
    def playing(self) -> bool:
        return self._speaker.music_ahead > 0

    def stop(self) -> str:
        self._stop.set()
        self._speaker.stop_music()
        return "Music stopped."

    @staticmethod
    def _gain(path: str) -> float:
        """Bring the first minute of a song to the loudness of LUK's voice."""
        power, total = [], 0
        with av.open(path) as container:
            resampler = av.AudioResampler(format="flt", layout="mono", rate=8000)
            for frame in container.decode(audio=0):
                for part in resampler.resample(frame):
                    audio = np.frombuffer(bytes(part.planes[0])[: part.samples * 4], np.float32)
                    power.append(float(np.mean(audio**2)))
                    total += len(audio)
                if total > 60 * 8000:
                    break
        level = 10 * np.log10(np.mean(power) + 1e-9) if power else VOICE
        return float(min(1.0, 10 ** ((VOICE - level) / 20)))

    def _decode(self, path: str, stop: threading.Event) -> None:
        """Stay five seconds ahead of playback instead of decoding the whole file."""
        try:
            gain = self._gain(path)
            with av.open(path) as container:
                resampler = av.AudioResampler(format="flt", layout="stereo", rate=RATE)
                for frame in container.decode(audio=0):
                    for part in resampler.resample(frame):
                        audio = np.frombuffer(bytes(part.planes[0])[: part.samples * 8], np.float32).reshape(-1, 2)
                        while self._speaker.music_ahead > 5 * RATE and not stop.wait(0.2):
                            pass
                        if stop.is_set():
                            return
                        self._speaker.add_music(audio * gain)
        except (OSError, av.error.FFmpegError) as error:
            logging.getLogger("luk").warning("cannot play the music file: %s", error)
