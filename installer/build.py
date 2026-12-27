"""Make dist/LUK-Setup.exe.   pip install -r installer/requirements.txt, then python installer/build.py"""
import shutil
import tempfile
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parents[1]
work = Path(tempfile.mkdtemp())
shutil.copytree(ROOT / "app", work / "app", ignore=shutil.ignore_patterns("__pycache__"))  # nothing but the program goes in
data = [f"--add-data={work / 'app'};app", *(f"--add-data={ROOT / name};." for name in ("requirements.txt", "README.md", "LICENSE", "THIRD_PARTY.md")), f"--add-data={ROOT / 'docs'};docs"]
PyInstaller.__main__.run([str(ROOT / "installer" / "window.py"), "--name=LUK-Setup", "--onefile", "--windowed", "--noconfirm", f"--icon={ROOT / 'app' / 'interface' / 'luk.ico'}", f"--paths={ROOT}",
                          f"--distpath={ROOT / 'dist'}", f"--workpath={work / 'build'}", f"--specpath={work}", *data])
