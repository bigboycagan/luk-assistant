"""Make dist/LUK-Setup.exe.   pip install -r installer/requirements.txt, then python installer/build.py"""
import ast
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def missing(root: Path) -> list[str]:
    """Parts of the program that the code asks for and that are not there, or that git would leave out."""
    git = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "app"], cwd=root, capture_output=True, text=True)
    here = {root / line for line in git.stdout.splitlines()} if git.returncode == 0 and git.stdout else set((root / "app").rglob("*.py"))
    lost = set()
    for file in sorted((root / "app").rglob("*.py")):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [name.name for name in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names = [node.module] + [f"{node.module}.{name.name}" for name in node.names if (root / node.module.replace(".", "/") / "__init__.py").exists()]
            else:
                continue
            for name in names:
                place = root / name.replace(".", "/")
                if name.split(".")[0] == "app" and place / "__init__.py" not in here and place.with_suffix(".py") not in here:
                    package = place.parent / "__init__.py"
                    if not (package in here and re.search(rf"\b{place.name}\b", package.read_text(encoding="utf-8"))):
                        lost.add(f"{name} (asked for in {file.relative_to(root)})")
    return sorted(lost)


if __name__ == "__main__":
    import PyInstaller.__main__

    if lost := missing(ROOT):
        sys.exit("Parts of the program are missing:\n" + "\n".join(lost))
    work = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / "app", work / "app", ignore=shutil.ignore_patterns("__pycache__"))  # nothing but the program goes in
    data = [f"--add-data={work / 'app'};app", *(f"--add-data={ROOT / name};." for name in ("requirements.txt", "README.md", "LICENSE", "THIRD_PARTY.md")), f"--add-data={ROOT / 'docs'};docs"]
    PyInstaller.__main__.run([str(ROOT / "installer" / "window.py"), "--name=LUK-Setup", "--onefile", "--windowed", "--noconfirm", f"--icon={ROOT / 'app' / 'interface' / 'luk.ico'}", f"--paths={ROOT}",
                              f"--distpath={ROOT / 'dist'}", f"--workpath={work / 'build'}", f"--specpath={work}", *data])
