"""Start file for the shortcut and for Windows startup. It runs under pythonw.exe, which has no console."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path[0] = str(ROOT)

from app.main import main  # noqa: E402

main()
