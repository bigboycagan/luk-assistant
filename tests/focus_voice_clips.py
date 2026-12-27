"""Synthetic sentences for the checks of Focus. Nothing is played: the voices write files into tests/output/focus."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
from app.configuration.settings import Settings  # noqa: E402
from app.speech.voice import Voice  # noqa: E402

FOLDER = Path(__file__).parent / "output" / "focus"
LINES = {
    "en": ["Scroll down.", "Go back.", "Hey Focus.", "Hey Focus, scroll down.", "Hey Focus, open the calculator.", "Switch to Chrome.", "Minimize this window.", "New tab.", "Click new message.",
           "Type hello, how are you?", "Open Spotify.", "Turn the volume down.", "Open the second message and tell me who wrote it.", "That's all.", "Find a good pasta recipe on YouTube.", "Settings.", "Open the message from my mother.", "Is it raining in Istanbul?", "Did you feed the cat this morning, darling?", "Play some jazz.", "I can hardly hear anything."],
    "other": ["Hey folks, how was your day?", "The focus of this lesson is history.", "Hey, look at the focus of the camera.", "We have to focus on the exam.", "Hey Luke, what time is it?", "Hey Lucas, come here.",
              "He focused on his work all day.", "Okay, for us it is fine."],
}


def clips(kinds=("en", "other")) -> list[tuple[str, str, np.ndarray]]:
    FOLDER.mkdir(parents=True, exist_ok=True)
    voice, made = Voice(Settings(tts_device="cpu")), []
    for kind in kinds:
        for i, line in enumerate(LINES[kind]):
            file = FOLDER / f"{kind}_{i}_{len(line)}.npy"
            if not file.exists():
                lang = "en"
                voice.load(lang)
                wave = np.concatenate(list(voice.stream(line, lang)))
                np.save(file, np.interp(np.arange(0, len(wave), 1.5), np.arange(len(wave)), wave).astype(np.float32))
            made.append((kind, line, np.load(file)))
    return made


if __name__ == "__main__":
    print(len(clips()), "clips")
