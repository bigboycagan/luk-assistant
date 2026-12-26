"""Real research and weather through the network and Qwen, without a voice. Usage: python tests/research_check.py "topic" """
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-research-")
sys.path.insert(0, str(Path(__file__).parents[1]))
from app.configuration.settings import load  # noqa: E402
from app.llm.ollama import OllamaChat  # noqa: E402
from app.tools.base import ToolError  # noqa: E402
from app.tools.briefs import Researcher  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.INFO, format="    %(message)s", stream=sys.stdout)
logging.getLogger("httpx").setLevel(logging.WARNING)
s = load()
llm = OllamaChat(s.ollama_url, s.llm_model, s.num_ctx, s.num_gpu, s.temperature, s.max_tokens)
r = Researcher(llm.think, tempfile.mkdtemp(prefix="luk-notes-"))
started = time.perf_counter()
try:
    print(r.research(sys.argv[1], "Answer in English."))
    print(f"--- {time.perf_counter() - started:.0f} s\n{r.last.read_text(encoding='utf-8')[:3500]}")
except ToolError as error:
    print("LUK:", error)
