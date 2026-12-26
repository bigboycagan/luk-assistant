"""'Check this out', with a real broken script on disk, a made-up screen and a made-up Qwen."""
from types import SimpleNamespace as S

import pytest

from app.tools.base import ToolError
from app.tools.checker import Checker, find_error

BROKEN = """def average(values):
    return sum(values) / len(value)


print(average([1, 2, 3]))
"""
TRACE = """Traceback (most recent call last):
  File "{path}", line 5, in <module>
    print(average([1, 2, 3]))
  File "{path}", line 2, in average
    return sum(values) / len(value)
NameError: name 'value' is not defined. Did you mean: 'values'?
"""


@pytest.fixture
def script(tmp_path):
    path = tmp_path / "report.py"
    path.write_text(BROKEN, encoding="utf-8")
    return path


def checker(path, screen, reply=""):
    asked = []
    files = S(search=lambda name: [S(path=str(path))])
    return Checker(S(read_text=lambda: screen), files, lambda prompt, limit: asked.append(prompt) or "You wrote value instead of values.", lambda rules, text: reply), asked


def test_find_error(script):
    error, file, line = find_error(TRACE.format(path=script))
    assert "NameError" in error and file == str(script) and line == 2
    # The way OCR reads a terminal
    assert find_error('File "C:\\\\work\\\\a.py", line 12\n SyntaxError: invalid syntax')[2] == 12
    assert find_error("src/app.js:14:7 - error TS2304: Cannot find name 'x'")[1:] == ("src/app.js", 14)
    assert find_error("just a web page about cats") == ("", "", 0)


def test_explains_and_repairs_after_a_yes(script):
    fixed = "```python\n" + BROKEN.replace("len(value)", "len(values)") + "```"
    c, asked = checker(script, ("Terminal", TRACE.format(path=script)), fixed)
    assert "value" in c.check_this()
    assert "NameError" in asked[0] and "2:     return sum" in asked[0]
    assert "report.py" in c.fix_question()
    assert script.read_text(encoding="utf-8") == BROKEN  # nothing changes before the yes
    assert c.fix_this().startswith("I've corrected report.py")
    assert "len(values)" in script.read_text(encoding="utf-8")
    old = [p for p in script.parent.iterdir() if ".old" in p.name]
    assert len(old) == 1 and old[0].read_text(encoding="utf-8") == BROKEN
    assert c.fix_question() is None


@pytest.mark.parametrize("reply", ["I cannot do that.", "```python\ndef average(:\n```", "```python\n```"])
def test_a_bad_repair_leaves_the_file_alone(script, reply):
    c, _ = checker(script, ("Terminal", TRACE.format(path=script)), reply)
    c.check_this()
    with pytest.raises(ToolError):
        c.fix_this()
    assert script.read_text(encoding="utf-8") == BROKEN


def test_a_file_that_changed_meanwhile_is_left_alone(script):
    c, _ = checker(script, ("Terminal", TRACE.format(path=script)), "```python\n" + BROKEN.replace("len(value)", "len(values)") + "```")
    c.check_this()
    script.write_text(BROKEN + "# mine\n", encoding="utf-8")
    with pytest.raises(ToolError, match="changed"):
        c.fix_this()


def test_editor_with_a_syntax_error_and_no_message(script):
    script.write_text("print('a'\nx = 1\n", encoding="utf-8")
    c, asked = checker(script, ("report.py - work - Visual Studio Code", "nothing useful here, only the menus of the editor"))
    c.check_this()
    assert "SyntaxError" in asked[0]


def test_libraries_are_never_repaired(tmp_path):
    path = tmp_path / "site-packages" / "lib.py"
    path.parent.mkdir()
    path.write_text(BROKEN, encoding="utf-8")
    c, _ = checker(path, ("Terminal", TRACE.format(path=path)))
    c.check_this()
    assert c.fix_question() is None
