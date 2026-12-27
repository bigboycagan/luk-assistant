"""Render the panel, the menu and the tray icons to pictures, without loading any model."""
import sys
from pathlib import Path
from types import SimpleNamespace as S

sys.path.insert(0, str(Path(__file__).parents[1]))
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.configuration.settings import Settings  # noqa: E402
from app.interface import look  # noqa: E402
from app.interface.glass import PAD, Glass, View, soften  # noqa: E402
from app.interface.pane import CORNER  # noqa: E402
from app.interface.panel import Panel  # noqa: E402
from app.shell.tray import Tray, icon  # noqa: E402

out = Path(sys.argv[1])
lang = "en"
app = QApplication(sys.argv[:1])
memory = S(name="Tony", address="", set_name=lambda *a: None,
           items=[{"kind": "project", "text": "I'm building a pirate sword game in Roblox", "at": "2026-12-26T14:02", "learned": True},
                  {"kind": "preference", "text": "I like the music loud", "at": "2026-12-26T14:10", "learned": False},
                  {"kind": "task", "text": "renew the laptop's thermal paste", "at": "2026-12-26T15:10", "learned": False}],
           talks=[{"text": "The user asked how black holes form and wanted a simpler explanation.", "at": "2026-12-26T15:31"}])


def shell(state, **more):
    service = S(engine=None, desk=None, settings=Settings(), loading=[], listening=True, mic_problem="", memory=memory, levels=lambda: (0.05, 0.14),
                mic=S(name="Headset (GK71 Pro)", active=True), interrupt=None)
    values = {"state": state, "user": "", "reply": "", "question": None, "problem": "", "notice": "", **more}
    service.interrupt = lambda: None
    result = S(service=service, open_panel=lambda *a: None, set_listening=None, restart=lambda: None, quit=lambda: None, **values)
    result.tray = S(refresh=lambda: None)
    return result


def window(kind, w, h):
    """Something to look through: a white page, a dark editor and a colourful picture."""
    if kind == "photo":
        y, x = np.mgrid[0:h, 0:w] / 90
        wave = np.stack([np.sin(x + y / 2) * 90 + 140, np.sin(y - x / 3 + 1) * 80 + 110, np.cos(x / 2 + y) * 90 + 130], axis=-1)
        return Image.fromarray(wave.clip(0, 255).astype(np.uint8))
    page = Image.new("RGB", (w, h), "#FFFFFF" if kind == "light" else "#1E1E1E")
    pen, face = ImageDraw.Draw(page), ImageFont.truetype("segoeui.ttf", 19)
    for row in range(h // 30):
        ink = ("#202124", "#1A0DAB", "#5F6368") if kind == "light" else ("#D4D4D4", "#569CD6", "#CE9178")
        pen.text((14 + row * 37 % 60, row * 30), "The quick brown fox jumps over the lazy dog, again and again" + " and on" * (row % 5), ink[row % 3], face)
    return page


def shoot(s, page="talk", over=False, behind="dark", bar=True):
    panel = Panel(s)
    panel._still, panel.is_open, panel._over = False, bar, over
    panel.show_page(page)
    panel.refresh("luk")
    for spring in (panel._open, panel._wide, panel._tall):
        spring.value = spring.target
    panel._lay()
    for _ in range(90):
        panel.orb.advance(0.016, 0.05, 0.14, False)
    panel.setWindowOpacity(0)
    panel.move(QPoint(-3000, 0))
    panel.show()
    app.processEvents()
    ratio = panel.devicePixelRatioF()
    back = window(behind, round(panel.width() * ratio), round(panel.height() * ratio))
    x, y, w, h = (round(v * ratio) for v in panel._body.geometry().getRect())
    seen, glass = np.asarray(back)[..., ::-1], Glass()
    around = seen[y - PAD : y + h + PAD, x - PAD : x + w + PAD]
    half = cv2.resize(np.ascontiguousarray(around), (around.shape[1] // 2, around.shape[0] // 2), interpolation=cv2.INTER_AREA)
    look_through = glass(View(soften(half), x - PAD, y - PAD), x, y, w, h, CORNER * ratio)
    panel._view = QImage(look_through.data, look_through.shape[1], look_through.shape[0], look_through.strides[0], QImage.Format.Format_RGB32).copy()
    panel.write_in(look.WHITE if glass.dark else look.BLACK)
    app.processEvents()
    shot = panel.grab()
    raw = np.ascontiguousarray(np.asarray(back))
    result = QPixmap.fromImage(QImage(raw.data, raw.shape[1], raw.shape[0], raw.strides[0], QImage.Format.Format_RGB888).copy())
    painter = QPainter(result)
    painter.drawPixmap(result.rect(), shot, QRect(0, 0, shot.width(), shot.height()))
    painter.end()
    panel.hide()
    return result


loading = shell("asleep")
loading.service.loading = ["voice", "mind"]
off = shell("asleep")
off.service.listening = False
talk = {"user": "How do black holes form?", "reply": "When a massive star runs out of fuel, its core collapses under its own weight. Past a certain mass nothing can stop it, not even light."}
ask = {"user": "Fix it", "reply": "You divide by the length of an empty list in line 12. Shall I fix report.py? I'd keep the old version.", "question": "Shall I?"}
shots = [shoot(shell("asleep"), behind="light", bar=False), shoot(shell("listening"), over=True), shoot(loading, behind="photo"), shoot(off, bar=False),
         shoot(shell("speaking", **talk), behind="light"), shoot(shell("speaking", **talk)), shoot(shell("listening", **ask), behind="photo"),
         shoot(shell("listening", **ask), behind="light"),
         shoot(shell("asleep"), "settings", behind="light"), shoot(shell("asleep"), "memory"), shoot(shell("asleep"), "settings", behind="photo")]
w, h = shots[0].width(), shots[0].height()
low = round(h * 0.5)  # the bars need less room than the pages
sheet = QPixmap(4 * w, 2 * low + h)
sheet.fill(QColor("#808080"))
painter = QPainter(sheet)
for i, shot in enumerate(shots):
    if i < 8:
        painter.drawPixmap(i % 4 * w, i // 4 * low, shot, 0, 0, w, low)
    else:
        painter.drawPixmap((i - 8) * w, 2 * low, shot)
painter.end()
sheet.save(str(out / f"panel_{lang}.png"))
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
strip.save(str(out / f"menu_{lang}.png"))
tray._menu.hide()
