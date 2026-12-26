"""Runs a program that LUK wrote in its own console, and leaves an error where LUK can read it."""
import runpy
import sys
import traceback
from pathlib import Path

path = Path(sys.argv[1])
sys.argv = [str(path)]
sys.path[0] = str(path.parent)
try:
    runpy.run_path(str(path), run_name="__main__")
except SystemExit:
    pass
except BaseException:
    text = traceback.format_exc()
    path.with_name("error.txt").write_text(text, encoding="utf-8")
    print(text)
if sys.stdin:  # there is none without a console
    input("\nPress Enter to close this window.")
