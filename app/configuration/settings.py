"""Settings with defaults. Values in settings.json at the project root override them."""
import json
import logging
from dataclasses import dataclass, field, fields
from pathlib import Path

ROOT = Path(__file__).parents[2]
FILE = ROOT / "settings.json"


@dataclass
class Settings:
    # Activation
    wake_word: bool = True  # False: LUK answers everything it hears
    conversation_seconds: float = 20.0  # how long LUK listens after a reply without the wake word
    clap_activation: bool = True
    claps_needed: int = 2
    only_me: bool = True  # once LUK knows the user's voice, obey no other. Claps and typing work for everyone
    clap_song: bool = True  # every pair of claps starts the song
    greeting_song: str | None = None  # a music file
    spotify_song: str = ""  # its Spotify link. With the Spotify app installed, the song plays there and not from the file
    # Songs that take turns at claps and "daddy's home", each {"link", "title", "speak_at"}. LUK waits with its words until the
    # song has reached that second; 0 is as soon as it can. Empty: the one song above
    entrance_songs: list = field(default_factory=list)
    entrance_minutes: float = 60  # two claps after this long without a word get the full greeting; 0 is every time
    clap_cooldown: float = 0.8  # the longest gap allowed between the two claps, and the quiet kept after a reaction
    briefing: bool = True  # time, computer and reminders after the greeting
    # Behaviour
    start_with_windows: bool = True
    learn: bool = True  # keep a line about each real conversation, and facts the user mentions
    welcome: bool = True  # greet when the user comes back
    away_minutes: float = 30  # how long counts as away
    warnings: bool = True  # LUK speaks up about heat, battery and disk space
    hot: int = 85  # graphics card, in degrees
    low_battery: int = 20  # percent
    # Computer control
    search_folders: list = field(default_factory=lambda: [
        "~/Desktop", "~/Documents", "~/Downloads", "~/Music", "~/Pictures", "~/Videos"])
    programs_folder: str = "~/Documents/LUK Programs"  # programs that LUK writes
    favourites: dict = field(default_factory=dict)  # name: link. LUK opens the link when the user asks for the name
    research_folder: str = "~/Documents/LUK Research"  # notes from "research this and brief me"
    research_contact: str = ""  # an e-mail or web address shown to Wikipedia, which answers no program without one. Empty: Wikipedia is not used
    search_url: str = "https://www.google.com/search?q="
    instructions: str = ""  # the user's standing rules, sent to LUK and to Mark with every request
    # Language model
    llm_model: str = "qwen3.5:9b"
    ollama_url: str = "http://127.0.0.1:11434"
    # Another program or a service that speaks the OpenAI format, such as "https://api.openai.com/v1". Empty: Ollama on this PC.
    # Whatever LUK hears then goes there as text. The key is kept by Windows and never stands here
    llm_address: str = ""
    num_ctx: int = 8192  # 4096 is too short for writing programs; the difference is 130 MB of GPU memory
    # Model layers on the GPU. 31 of 33 leaves room for Whisper and Kokoro on an 8 GB card. -1 lets Ollama decide.
    num_gpu: int = 31
    temperature: float = 0.3
    max_tokens: int = 320
    history_messages: int = 20
    max_steps: int = 8  # tool rounds for one request
    # Focus: does at once what it is told. Empty: LUK's model, which is already loaded
    focus_model: str = ""
    focus_shows_first: bool = False  # Focus shows each click and each text, and waits for a yes
    focus_address: str = ""  # as llm_address, for Focus
    # The coworker: a large model for real software projects, run by llama.cpp while the small one steps aside. Paths are inside models/
    coworker_address: str = ""  # as llm_address, for Mark. Empty: the file below, run on this PC
    coworker_name: str = ""  # the model's name at that address
    coworker_program: str = "llama.cpp/bin/llama-server.exe"
    coworker_model: str = "coder/qwen4-35b-00001-of-00002.gguf"
    coworker_model_extra: str = "coder/qwen4-35b-00002-of-00002.gguf"  # its n-gram table; empty for a model in one file
    coworker_eyes: str = "coder/mmproj.gguf"  # lets it see pictures; empty for none
    coworker_context: int = 49152
    coworker_options: list = field(default_factory=lambda: ["-ngl", "99", "--moe-cache-fit", "--spec-type", "draft-mtp", "--spec-draft-n-max", "2"])
    projects_folder: str = "~/Documents/LUK Projects"  # new projects go here
    habits: bool = True  # offer what the user usually does at this time
    teasing: bool = True  # now and then a remark about something that really happened
    # Speech recognition
    whisper_model: str = "small.en"
    whisper_device: str = "cuda"
    whisper_compute: str = "int8_float16"
    english_voice: str = "peter"  # "peter" speaks on the processor, "kokoro" on the graphics card
    # The Kokoro voice. "a,b" blends two voices equally.
    voices: dict = field(default_factory=lambda: {"en": "bm_lewis,bm_george"})
    voice_speed: float = 1.0
    voice_pitch: float = 0.92  # below 1 is deeper
    sentence_pause: float = 0.22  # seconds of silence after each sentence
    tts_device: str = "auto"
    volume: float = 1.0
    # Audio devices: None is the Windows default, or a device number from `python -m sounddevice`
    input_device: int | None = None
    output_device: int | None = None
    # Turn taking
    vad_threshold: float = 0.5
    end_silence: float = 0.65  # seconds of silence that end the user's turn
    interrupt_threshold: float = 0.7
    interrupt_after: float = 0.2  # seconds of speech needed to interrupt LUK


def load(path: Path = FILE) -> Settings:
    settings = Settings()
    if path.exists():
        known = {f.name for f in fields(Settings)}
        for key, value in json.loads(path.read_text(encoding="utf-8")).items():
            if key in known:
                setattr(settings, key, value)
            else:  # LUK runs without a window, so an old or misspelled setting must not stop it
                logging.getLogger("luk").warning("unknown setting in %s: %s", path.name, key)
    return settings


def save(changes: dict, path: Path = FILE) -> None:
    """Write only the given values, and keep the others in the file."""
    stored = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    path.write_text(json.dumps({**stored, **changes}, indent=2, ensure_ascii=False) + chr(10), encoding="utf-8")
