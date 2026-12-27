"""The setup is not built when a part of the program is missing, as it was for v1.0.0."""
from pathlib import Path

from installer.build import missing


def test_nothing_is_missing():
    assert missing(Path(__file__).parents[1]) == []


def test_a_missing_part_is_named(tmp_path):
    (tmp_path / "app" / "tools").mkdir(parents=True)
    (tmp_path / "app" / "__init__.py").write_text("")
    (tmp_path / "app" / "main.py").write_text("from app.tools.eyes import look\nimport os\n")
    assert [line.split()[0] for line in missing(tmp_path)] == ["app.tools.eyes"]
