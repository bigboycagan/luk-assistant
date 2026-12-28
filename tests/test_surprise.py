"""Surprise me: another one each time, only what fits, and never an error to the user while one of them works."""
import threading

import httpx
import pytest

from app.coworker import browser
from app.memory.store import Store
from app.tools import surprise
from app.tools.base import ToolError
from app.tools.surprise import Surprise

HOME = {"name": "Ankara", "latitude": 39.9, "longitude": 32.9}


@pytest.fixture
def one(tmp_path, monkeypatch):
    monkeypatch.setattr(surprise, "FOLDER", tmp_path)
    shown = []
    made = Surprise(lambda: HOME, lambda: shown.append("music"), Store("s", [], tmp_path), shown.append)
    made.shown = shown
    return made


def test_it_is_another_one_each_time(one, monkeypatch):
    for kind in ("sky", "painting", "day", "station", "music"):
        monkeypatch.setattr(one, f"_{kind}", lambda kind=kind: kind)
    said = [one.me() for _ in range(12)]
    assert all(a != b for a, b in zip(said, said[1:])) and len(set(said[:4])) == 4


def test_without_internet_there_is_still_one(one, monkeypatch):
    def fail(*a, **k):
        raise httpx.ConnectError("no")
    monkeypatch.setattr(surprise.httpx, "get", fail)
    assert all("sir" in one.me() for _ in range(6))


def test_the_moment_counts(one):
    assert all("music" not in one._choices(3) for _ in range(30))
    one._home = dict
    assert all({"sky", "station"}.isdisjoint(one._choices(22)) for _ in range(30))
    one._home, one._play = dict, None
    one._painting = one._day = lambda: (_ for _ in ()).throw(OSError())
    with pytest.raises(ToolError):
        one.me()


@pytest.mark.skipif(not browser.edge(), reason="needs Edge")
@pytest.mark.parametrize("kind", ["sky", "painting"])
def test_the_pages_open_without_an_error(one, tmp_path, kind):
    getattr(one, f"_{kind}")()
    page = browser.Browser(tmp_path / "b", ["--disable-gpu", "--no-first-run"], threading.Event())
    try:
        page.size(1400, 800)
        page.open(surprise.Path(one.shown[0]).as_uri())
        page.wait(2)
        assert not page.errors and "ABOUT" not in surprise.Path(one.shown[0]).read_text(encoding="utf-8")
        (surprise.Path("tests/output") / f"surprise_{kind}.png").write_bytes(page.shot())
    finally:
        page.close()
