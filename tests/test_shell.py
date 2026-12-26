"""Tray and panel behaviour, drawn into memory instead of on the screen."""
import os
import subprocess
import sys
import time
from types import SimpleNamespace as S

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app.configuration.settings import ROOT, Settings
from app.interface.look import Spring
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
    service = S(engine=None, settings=Settings(), loading=[], listening=True, mic_problem="", memory=memory, levels=lambda: (0.0, 0.0), mic=S(name="Headset", active=True),
                set_language=lambda lang: calls.append(lang), type=lambda text: calls.append(text), answer=lambda yes: calls.append(yes), interrupt=lambda: calls.append("stop"),
                change=lambda name, value: calls.append((name, value)))
    s = S(service=service, calls=calls, state="asleep", user="", reply="", question=None, problem="", notice="")
    s.open_panel = lambda page="talk": calls.append(f"open {page}")
    s.set_listening = lambda on: calls.append(("listen", on))
    s.restart, s.quit = lambda: calls.append("restart"), lambda: calls.append("exit")
    s.tray = S(refresh=lambda: None)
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
    assert shell.calls == ["open talk", ("listen", False), "open memory", "open settings", "restart", "exit"]


def test_panel_hides_and_comes_back_as_the_same_window(app, shell):
    from app.interface.panel import Panel

    panel = Panel(shell)
    panel.open()
    run(app, 0.8)
    assert panel.isVisible() and panel._timer.isActive() and panel.windowOpacity() > 0.99
    panel.close()
    run(app, 0.8)
    assert not panel.isVisible() and not panel._timer.isActive()
    panel.open("settings")
    panel.dismiss()  # changing one's mind in the middle of the movement
    run(app, 0.05)
    panel.open("settings")
    run(app, 0.8)
    assert panel.isVisible() and panel.page == "settings"
    panel.show_page("talk")
    run(app, 1)
    panel._first.input.setText("what time is it")
    panel._first.input.returnPressed.emit()
    assert "what time is it" in shell.calls and panel._second is None
    panel.close()
    run(app, 0.8)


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
