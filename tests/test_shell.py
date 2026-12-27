"""Tray and panel behaviour, drawn into memory instead of on the screen."""
import os
import subprocess
import sys
import time
from types import SimpleNamespace as S

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QSystemTrayIcon

from app.configuration.settings import ROOT, Settings
from app.interface.look import Spring
from app.interface.words import WORDS
from app.shell.instance import Instance
from app.shell.tray import Tray

Click = QSystemTrayIcon.ActivationReason


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    return app


@pytest.fixture
def shell():
    calls = []
    memory = S(name="", address="", items=[], talks=[], set_name=lambda *a: None)
    service = S(engine=None, desk=None, focus=S(returning=None, loaded=None, holds=False), settings=Settings(), loading=[], listening=True, mic_problem="", memory=memory, levels=lambda: (0.0, 0.0), mic=S(name="Headset", active=True),
                set_language=lambda lang: calls.append(lang), type=lambda text: calls.append(text), answer=lambda yes: calls.append(yes), interrupt=lambda: calls.append("stop"),
                change=lambda name, value: calls.append((name, value)))
    s = S(service=service, calls=calls, state="asleep", user="", reply="", question=None, problem="", notice="")
    s.open_panel = lambda page="talk": calls.append(f"open {page}")
    s.set_listening = lambda on: calls.append(("listen", on))
    s.restart, s.quit = lambda: calls.append("restart"), lambda: calls.append("exit")
    s.tray = S(refresh=lambda: None)
    s.open_models, s.open_focus = lambda: calls.append("models"), lambda: calls.append("focus")
    s.type_focus = lambda: calls.append("type")
    return s


def run(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def test_one_click_is_the_menu_and_two_are_the_panel(app, shell):
    tray = Tray(shell)
    tray.activated.emit(Click.Trigger)
    run(app, 0.5)
    assert tray._menu.isVisible() and shell.calls == []
    tray._menu.hide()
    tray.activated.emit(Click.Trigger)
    tray.activated.emit(Click.DoubleClick)
    run(app, 0.5)
    assert not tray._menu.isVisible() and shell.calls == ["open talk"]


def test_every_menu_item_does_something(app, shell):
    tray = Tray(shell)
    for action in tray._menu.actions():
        if action.isEnabled() and not action.isSeparator() and not action.menu():
            action.trigger()
    assert shell.calls == ["open talk", "focus", "type", ("listen", False), "open memory", "open settings", "restart", "exit"]


def click(panel, spot):
    QTest.mouseClick(panel, Qt.MouseButton.LeftButton, pos=spot)


def right_click(panel, spot):
    QApplication.sendEvent(panel, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, spot, panel.mapToGlobal(spot)))


def orb_of(panel):
    return panel.orb.mapTo(panel, panel.orb.rect().center())


def test_only_the_orb_rests_on_the_screen(app, shell):
    from app.interface.panel import ROW, Panel

    panel = Panel(shell)
    panel.rest()
    run(app, 0.8)
    assert panel.isVisible() and not panel.is_open and panel._body.width() == ROW == panel._body.height()
    for kind in ("state", "luk", "user", "mic"):  # a clap, a reminder: LUK speaks, but the bar stays closed
        shell.state, shell.reply = "speaking", "You are perfect, sir."
        panel.refresh(kind)
    run(app, 0.3)
    assert not panel.is_open and panel._body.width() == ROW
    right_click(panel, orb_of(panel))
    assert shell.calls == [("listen", False)] and not panel.is_open
    shell.state, shell.service.listening = "asleep", False
    panel.refresh("mic")
    assert panel.orb.state == "off"
    right_click(panel, orb_of(panel))
    assert shell.calls[-1] == ("listen", True)
    click(panel, orb_of(panel))  # opens the glass, and another click folds it
    run(app, 0.8)
    assert panel.is_open and panel._body.width() > ROW
    click(panel, orb_of(panel))
    run(app, 0.8)
    assert not panel.is_open and panel._body.width() == ROW and len(shell.calls) == 2
    panel.vanish()
    run(app, 0.8)
    assert not panel.isVisible() and not panel._timer.isActive()


def test_dragging_the_orb_does_not_touch_the_microphone(app, shell):
    from app.interface.panel import Panel

    panel = Panel(shell)
    panel.rest()
    run(app, 0.6)
    start, spot = panel._home, orb_of(panel)
    QTest.mousePress(panel, Qt.MouseButton.LeftButton, pos=spot)
    QTest.mouseMove(panel, spot + QPoint(0, 60))
    QTest.mouseRelease(panel, Qt.MouseButton.LeftButton, pos=orb_of(panel))
    assert shell.calls == [] and panel._home != start
    panel.vanish()
    run(app, 0.6)


def test_a_conversation_moves_only_the_orb_and_an_opened_bar_folds_afterwards(app, shell, monkeypatch):
    from app.interface import panel as module

    monkeypatch.setattr(module, "LINGER", 0.5)
    monkeypatch.setattr(module.Panel, "isActiveWindow", lambda self: False)
    panel = module.Panel(shell)
    panel.rest()
    for state, kind in (("hearing", "called"), ("thinking", "state"), ("speaking", "luk")):
        shell.state = state
        panel.refresh(kind)
        run(app, 0.3)
        assert not panel.is_open and panel._body.width() == module.ROW and panel.orb.state == state
    panel.open()
    run(app, 1.6)
    assert panel.is_open and panel._body.width() > module.ROW  # it stays open during the conversation
    shell.state = "asleep"
    panel.refresh("state")
    run(app, 2.5)
    assert not panel.is_open and panel.isVisible() and panel._body.width() == module.ROW
    shell.question = "Shall I?"
    panel.refresh("confirm")
    assert not panel.is_open  # LUK asks aloud, and the buttons are one click away
    shell.question = None
    panel.vanish()
    run(app, 0.8)


def test_panel_folds_and_opens_as_the_same_window(app, shell):
    from app.interface.panel import ROW, WIDE, Panel

    panel = Panel(shell)
    panel.open()
    run(app, 0.8)
    assert panel.isVisible() and panel._timer.isActive() and panel.windowOpacity() > 0.99
    assert panel._body.height() == ROW and ROW < panel._body.width() < WIDE  # with nothing to say it is only the bar
    panel.close()
    run(app, 0.8)
    assert panel.isVisible() and panel._body.width() == ROW
    panel.open("settings")
    panel.dismiss()  # changing one's mind in the middle of the movement
    run(app, 0.05)
    panel.open("settings")
    run(app, 0.8)
    assert panel.isVisible() and panel.page == "settings"
    panel.show_page("talk")
    run(app, 1)
    panel.input.setText("what time is it")
    panel.input.returnPressed.emit()
    assert "what time is it" in shell.calls and panel._second is None
    panel.vanish()
    run(app, 0.8)


def test_bar_opens_for_an_answer_and_closes_again(app, shell):
    from app.interface.panel import ANSWER, ROW, WIDE, Panel

    panel = Panel(shell)
    panel.open()
    shell.state, shell.user = "thinking", "how do black holes form"
    panel.refresh("user")
    assert panel.input.placeholderText().startswith("how do") and panel.button.kind == "stop"
    panel.button.click()
    assert shell.calls == ["stop"]
    shell.state, shell.reply = "speaking", "A star collapses under its own weight."
    panel.refresh("luk")
    run(app, 1)
    short = panel._body.height()
    assert short > ROW and panel._body.width() == WIDE and panel.answer.isVisible()
    shell.reply = "A star collapses under its own weight. " * 40
    panel.refresh("luk")
    run(app, 1)
    assert short < panel._body.height() == ROW + ANSWER  # a long answer scrolls
    shell.state, shell.user, shell.reply = "asleep", "", ""
    panel.refresh("state")
    run(app, 1)
    assert panel._body.height() == ROW and panel.button.kind == "mic"
    panel.button.click()
    assert shell.calls[-1] == ("listen", False)
    panel.vanish()
    run(app, 1)


def test_shortcuts_are_edited_on_the_settings_page(app, shell):
    from app.interface.pages import SettingsPage

    shell.service.settings.favourites = {"Night Train": "https://example.org/a"}
    page = SettingsPage(shell, WORDS["en"])
    fields = [f for f in page.findChildren(QLineEdit)]
    assert [f.text() for f in fields] == ["Night Train", "https://example.org/a", "", ""]
    fields[1].setText("https://example.org/b")
    fields[1].editingFinished.emit()
    assert shell.calls[-1] == ("favourites", {"Night Train": "https://example.org/b"})
    fields[2].setText("News")
    fields[2].editingFinished.emit()
    assert len(shell.calls) == 1  # a name alone is not a shortcut yet
    fields[3].setText("https://example.org/news")
    fields[3].editingFinished.emit()
    assert shell.calls[-1][1]["News"] == "https://example.org/news"


def test_an_old_answer_is_not_there_the_next_time(app, shell):
    from app.interface.panel import ROW, Panel

    panel = Panel(shell)
    shell.reply, shell.told = "Something from this morning.", time.monotonic() - 3600
    panel.open()
    run(app, 1)
    assert panel._body.height() == ROW
    panel.vanish()
    run(app, 1)


def test_second_start_only_reports(app):
    first, heard = Instance("luk-unit-test"), []
    assert first.claim()
    first.asked.connect(heard.append)
    code = "from app.shell.instance import Instance as I; i = I('luk-unit-test'); assert not i.claim(); assert i.tell('open')"
    second = subprocess.Popen([sys.executable, "-c", "from PySide6.QtCore import QCoreApplication as A; a = A([]); " + code], cwd=ROOT)
    while second.poll() is None:
        run(app, 0.05)
    run(app, 0.3)
    assert second.returncode == 0
    assert heard == ["open"]


def test_spring_settles_without_overshoot():
    spring, seen = Spring(0.0), []
    spring.target = 1.0
    while spring.step(0.016):
        seen.append(spring.value)
    assert spring.value == 1.0 and max(seen) <= 1.0 and len(seen) < 80
