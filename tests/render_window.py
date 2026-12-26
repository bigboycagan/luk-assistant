"""Render the panel, the menu and the tray icons to pictures, without loading any model."""
import sys
from pathlib import Path
from types import SimpleNamespace as S

sys.path.insert(0, str(Path(__file__).parents[1]))
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.configuration.settings import Settings  # noqa: E402
from app.interface.panel import Panel  # noqa: E402
from app.shell.tray import Tray, icon  # noqa: E402

out = Path(sys.argv[1])
app = QApplication(sys.argv[:1])
memory = S(name="Alex", address="", set_name=lambda *a: None,
           items=[{"kind": "project", "text": "I'm building a space game in Roblox", "at": "2026-12-26T14:02", "learned": True},
                  {"kind": "preference", "text": "I like the music loud", "at": "2026-12-26T14:10", "learned": False},
                  {"kind": "task", "text": "renew the laptop's thermal paste", "at": "2026-12-26T15:10", "learned": False}],
           talks=[{"text": "The user asked how black holes form and wanted a simpler explanation.", "at": "2026-12-26T15:31"}])


def shell(state, **more):
    service = S(engine=None, settings=Settings(), loading=[], listening=True, mic_problem="", memory=memory, levels=lambda: (0.05, 0.14),
                mic=S(name="Headset", active=True))
    values = {"state": state, "user": "", "reply": "", "question": None, "problem": "", "notice": "", **more}
    result = S(service=service, open_panel=lambda *a: None, set_listening=None, restart=lambda: None, quit=lambda: None, **values)
    result.tray = S(refresh=lambda: None)
    return result


def shoot(s, page="talk"):
    panel = Panel(s)
    panel._still = False
    panel.show_page(page, slide=False)
    panel._first.refresh()
    for _ in range(90):
        panel._first.lens.advance(0.016, 0.05, 0.14, False)
    panel.setWindowOpacity(0)
    panel.move(QPoint(-3000, 0))
    panel.show()
    app.processEvents()
    return panel.grab()


loading = shell("asleep")
loading.service.loading = ["voice", "mind"]
off = shell("asleep")
off.service.listening = False
shots = [shoot(loading), shoot(shell("asleep")), shoot(shell("thinking", user="Hey LUK, check this out")),
         shoot(shell("speaking", user="How do black holes form?", reply="When a massive star runs out of fuel, its core collapses under its own weight. Past a certain mass nothing can stop it, not even light.")),
         shoot(shell("listening", user="Fix it", reply="You divide by the length of an empty list in line 12. Shall I fix report.py? I'd keep the old version.", question="Shall I?")),
         shoot(off), shoot(shell("asleep"), "settings"), shoot(shell("asleep"), "memory")]
ratio = shots[0].devicePixelRatio()
w, h = shots[0].width(), shots[0].height()
sheet = QPixmap(4 * w, 2 * h)
sheet.fill(QColor("#5B6770"))
painter = QPainter(sheet)
for i, shot in enumerate(shots):
    shot.setDevicePixelRatio(1)
    painter.drawPixmap(i % 4 * w, i // 4 * h, shot)
painter.end()
sheet.save(str(out / "panel.png"))
tray = Tray(shell("asleep"))
tray.hide()
tray._menu.move(-3000, 0)
tray._menu.popup(QPoint(-3000, 0))
app.processEvents()
menu = tray._menu.grab()
strip = QPixmap(menu.width() + 220, max(menu.height(), 160))
strip.fill(QColor("#1C1C1C"))
painter = QPainter(strip)
painter.drawPixmap(0, 0, menu)
for row, state in enumerate(("on", "loading", "off")):
    painter.drawPixmap(menu.width() + 20, 10 + 50 * row, icon(state).pixmap(16, 16))
    painter.drawPixmap(menu.width() + 60, 10 + 50 * row, icon(state).pixmap(32, 32))
painter.end()
strip.save(str(out / "menu.png"))
tray._menu.hide()
