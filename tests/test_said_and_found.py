"""How the user really talks, and the bugs that Mark found in LUK's own code."""
from app.coworker.workspace import Workspace
from app.focus import agent
from app.tools import rates, web


def test_the_amount_belongs_to_the_currency_beside_it():
    for said in ("how much lira is 100 dollars", "how many lira is 100 dollars"):
        assert rates.asked(said) == {"amount": "100", "of": "USD", "into": "TRY"}, said
    assert rates.asked("how many lira is a dollar") == {"amount": "1", "of": "USD", "into": "TRY"}


def test_a_thousand_is_a_thousand_and_a_root_alone_is_a_sum():
    from app.tools import sums
    assert [rates.plain(n) for n in ("1,000", "1.000", "1.500,50", "1,5", "0.125", "12", "1,234,567")] == ["1000", "1000", "1500.50", "1.5", "0.125", "12", "1234567"]
    assert rates.asked("how much lira is 1,000 dollars")["amount"] == "1000"
    assert sums.result("square root of 16") == 4 and sums.result("16") is None


def test_an_address_keeps_its_capitals():
    assert web.site("YouTube.com/watch?v=aBc") == "https://youtube.com/watch?v=aBc" and web.site("youtube.com?x=1") == "https://youtube.com?x=1"
    assert web.site("GitHub") == "https://github.com" and web.site("nothing here") is None


def test_a_correction():
    assert agent._MEANT.fullmatch("no, I meant the bicycle one")[1] == "the bicycle one" and not agent._MEANT.fullmatch("no, leave it")


def test_one_yes_covers_the_same_again_but_nothing_new():
    old = '{"starts other programs": ["a.py"], "uses the network": ["a.py, for x.com", "b.py, for y.com"]}'
    assert Workspace._within({"uses the network": ["a.py, for x.com"]}, old)
    assert not Workspace._within({"uses the network": ["c.py, for x.com"]}, old) and not Workspace._within({"deletes files": [""]}, old) and not Workspace._within({"x": []}, "size")
