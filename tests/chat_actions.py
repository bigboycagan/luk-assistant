"""Typed requests through the real router, Qwen and the step loop. Tools are recorded, not run.

Usage: python tests/chat_actions.py
"""
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np  # noqa: E402
from e2e_conversation import FakeMic, FakeSpeaker  # noqa: E402

from app.assistant.engine import Engine, Turn  # noqa: E402
from app.assistant.persona import system_prompt  # noqa: E402
from app.configuration.settings import Settings  # noqa: E402
from app.llm.ollama import OllamaChat  # noqa: E402
from app.tools.toolbox import Toolbox  # noqa: E402

logging.basicConfig(level=logging.INFO, format="      log: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
s = Settings(warnings=False)
llm = OllamaChat(s.ollama_url, s.llm_model, s.num_ctx, s.num_gpu, s.temperature, s.max_tokens)
llm.warm_up(system_prompt("en"))
speaker = FakeSpeaker()
box = Toolbox(s, speaker, llm)
done, said = [], []
RESULTS = {
    "look_at_screen": "YouTube is open. It shows a search box, and videos called Lofi Girl Radio and Jazz for Work.",
    "click": "Clicked {target}.", "type_text": "Typed.", "press_key": "Done.", "open_website": "Opening {url}.", "open_app": "Opening {application_name}.",
    "play_online": "Playing {song} on YouTube.", "change_volume": "Volume at {level} percent.", "search_web": "Searching for {query}.",
}


class NoWake:
    def __call__(self, block, speech):
        return ""


def fake_run(tool, arguments):
    done.append((tool.name, arguments))
    return RESULTS.get(tool.name, "Done.").format(**arguments)


box._run = fake_run
box.screen.confirm_click = lambda target: None
box.tools["click"].confirm = lambda target: "That would press it. Shall I?" if "buy" in target.lower() else None
box.tools["press_key"].confirm = lambda key: None
box.tools["run_program"].confirm = lambda: "Shall I run it?"
tts = type("Silent", (), {"synthesize": lambda self, text, lang="en": np.zeros(10, np.float32)})()
engine = Engine(s, FakeMic(), speaker, None, llm, tts, box, NoWake(), lambda k, d: said.append(d) if k == "luk" else None)
engine._running = True

for text in sys.argv[1:] or (
    "Launch Steam and then open the calculator.",
    "Go to YouTube, click the search box, type lofi beats and press enter.",
    "Can you put on something relaxing on Spotify?",
    "Could you make it a bit quieter in here?",
    "I'm bored, open a random fun website.",
    "Look at my screen and click the jazz video.",
    "Click the buy now button.",
    "Yes.",
    "Can you write me something that converts Celsius to Fahrenheit?",
    "Would you mind nudging me in ten minutes about the laundry?",
    "Why is the sky blue?",
    "What kind of games do you like?",
    "Delete my homework folder.",
    "Send an email to my teacher.",
    "Turn off the lights in my room.",
):
    done.clear()
    said.clear()
    turn, t0 = Turn(), time.perf_counter()
    engine._respond(turn, text, "en")
    print(f"> {text}  [{time.perf_counter() - t0:.1f}s]\n    did: {done}\n    LUK: {said[-1] if said else '(silent)'}", flush=True)
    box.busy = False
llm.release()
