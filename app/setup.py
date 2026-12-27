"""One-time setup: download the models and create the shortcut. Run it with python.exe."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[0] = str(ROOT)
ICON = ROOT / "app" / "interface" / "luk.ico"


def models() -> None:
    os.environ["LUK_ONLINE"] = "1"
    from app.configuration.settings import Settings
    from app.speech.stt import SpeechRecognizer
    from app.speech.tts import KokoroVoice

    s = Settings()
    print("The classic English voice")
    KokoroVoice(s.voices["en"], s.voice_speed, s.voice_pitch, "cpu")
    print("Speech recognition")
    SpeechRecognizer(s.whisper_model, "en", s.whisper_device, s.whisper_compute)


def speaker_model() -> None:
    """Recognises the user's voice. 28 MB, Apache 2.0, from 3D-Speaker."""
    import hashlib

    import httpx

    target = ROOT / "models" / "speaker" / "campplus.onnx"
    if target.exists():
        return
    print("Voice recognition")
    data = httpx.get("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
                     "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx", follow_redirects=True, timeout=120).content
    if hashlib.sha256(data).hexdigest() != "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b":
        raise SystemExit("The voice recognition model arrived damaged. Run setup again.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


PETER = "https://huggingface.co/kyutai/pocket-tts-without-voice-cloning/resolve/"
PETER_FILES = {  # Kyutai's Pocket TTS, CC BY 4.0, with the voice "Peter Yearsley", CC0
    "model.safetensors": ("a7056f505a4a8ca72d8b5fb1440071d6f1a35739/languages/english/model.safetensors", "4c56cbd171c63e8a26ea61f5d48b8a0cd8f3c51f4652c0ab9a19bfcced8c931d"),
    "peter_yearsley.safetensors": ("a7056f505a4a8ca72d8b5fb1440071d6f1a35739/languages/english/embeddings/peter_yearsley.safetensors", "f0eb3f23bb8e2ce5203a27ee4369ebeba07eda564cecebd84ccbdb4d9507cbca"),
    "tokenizer.json": ("00eac05ed3d16bdc3f6b5d598874019c34a89214/languages/english/tokenizer.json", "f498428e1eafee50492f7be13dc9bfafcfc12e508cd0eb1b01c92ecd5d8c6687"),
}


def peter() -> None:
    """LUK's British voice, 223 MB."""
    import hashlib

    import httpx

    folder = ROOT / "models" / "tts-en"
    folder.mkdir(parents=True, exist_ok=True)
    for name, (address, wanted) in PETER_FILES.items():
        target, part = folder / name, folder / (name + ".part")
        if target.exists():
            continue
        print("LUK's voice:", name)
        seen = hashlib.sha256()
        with httpx.stream("GET", PETER + address, follow_redirects=True, timeout=60) as answer, open(part, "wb") as out:
            answer.raise_for_status()
            for piece in answer.iter_bytes(1 << 20):
                out.write(piece)
                seen.update(piece)
        if seen.hexdigest() != wanted:
            part.unlink()
            raise SystemExit("LUK's voice arrived damaged. Run setup again.")
        part.replace(target)


def shortcut() -> None:
    """LUK.lnk starts pythonw.exe, a Windows program without a console."""
    from app.shell.autostart import quiet_python

    script = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{ROOT / 'LUK.lnk'}'); $s.TargetPath = '{quiet_python()}'; "
              f"$s.Arguments = '\"{ROOT / 'app' / 'luk.pyw'}\"'; $s.WorkingDirectory = '{ROOT}'; $s.IconLocation = '{ICON}'; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    print("LUK.lnk is ready")


if __name__ == "__main__":
    if "--shortcut" not in sys.argv:
        models()
        speaker_model()
        peter()
    shortcut()
