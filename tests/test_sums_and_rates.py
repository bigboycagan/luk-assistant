"""Sums and exchange rates are never left to the language model."""
import pytest

from app.tools import rates, router, sums

RIGHT = {"What's 847 times 36?": "30,492", "What's 15 percent of 240 plus 12?": "48", "what is 10 divided by 4": "2.5",
         "square root of 144 plus 1": "13", "2 to the power of 10": "1,024", 
         "half of 90 plus 5": "50", "1,000,000 divided by 8": "125,000", "Hey LUK, what's 7 x 8?": "56", "7 - 10": "-3", "What is seventeen times twenty three?": "391", "seven times eight": "56"}
NOT = ["24/7", "Play 99 Problems", "What is the meaning of life?", "Call me at 5", "28-12-2026", "Remind me in 10 minutes", "What happened in 1989?", "5 / 0", "hi"]


@pytest.mark.parametrize("said, wanted", RIGHT.items())
def test_sums_are_worked_out(said, wanted):
    assert sums.spoken(sums.result(said)) == wanted


@pytest.mark.parametrize("said", NOT)
def test_other_words_are_no_sums(said):
    assert sums.result(said) is None


def test_money_is_heard():
    assert rates.asked("How much is 50 euros in dollars?") == {"amount": "50", "of": "EUR", "into": "USD"}
    assert rates.asked("how many lira is a dollar") == {"amount": "1", "of": "USD", "into": "TRY"}
    for other in ("How much does a pound of feathers weigh?", "Is a pound of feathers heavier than a pound of gold?", "I found a dollar", "Tell me about the euro", "Give me a dollar sign"):
        assert rates.asked(other) is None


def test_a_rate_is_told_with_its_day(monkeypatch):
    import datetime as dt
    from types import SimpleNamespace
    monkeypatch.setattr(rates.httpx, "get", lambda *a, **k: SimpleNamespace(json=lambda: {"date": dt.date.today().isoformat(), "rates": {"TRY": 51.604}}))
    assert rates.tell("1", "USD", "TRY") == "One dollar is 51.60 lira, sir." and rates.tell("100", "dollars", "lira") == "100 dollars are 5,160 lira, sir."


@pytest.mark.parametrize("said, wanted", [
    ("Remind me tomorrow at eight to take out the trash, and tell me what the weather will be", None), ("Remind me at eight to call mum and dad", "set_reminder"),
    ("Play something by Tarkan, but not too loud", None), ("What's on my screen?", "look_at_screen"), ("Play Back in Black", "play_online")])
def test_english_wishes_with_two_parts_are_not_cut(said, wanted):
    from types import SimpleNamespace as S
    box = S(favourites=S(spoken=lambda s: None), modes=S(names={}), apps=S(find=lambda n: None, browsers={}), media=S(has_spotify=lambda: True, usual="spotify", place=lambda s: "spotify"))
    found = router.route(said, box)
    assert (found[0] if found else None) == wanted


def test_a_reminder_and_one_more_thing():
    from types import SimpleNamespace as S
    from app.assistant.engine import Engine
    box = S(favourites=S(spoken=lambda s: None), modes=S(names={}), apps=S(find=lambda n: None, browsers={}), media=S(has_spotify=lambda: True, usual="spotify", place=lambda s: "spotify"))
    for words, said in ((router, "Remind me tomorrow at eight to call mum and dad, and turn the volume down"),):
        found = Engine._several(S(_words=words, tools=box), said)
        assert [name for name, _ in found] == ["set_reminder", "change_volume"], found
    assert router.route("open a new tab and go to reddit.com", box) == ("open_website", {"url": "reddit.com"}) and router.route("What's my name", box) == ("tell_name", {})
