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
    print("English voice")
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
    shortcut()
