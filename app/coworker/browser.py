"""An invisible browser in which Mark tries the pages that it made: it looks at them, clicks, types, and hears of every error.

It is Edge, driven over its own debugging port on this PC. The page reaches nothing but the shelves of fonts and libraries, as before.
"""
import base64
import json
import os
import re
import socket
import struct
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from app.coworker.progress import listed


class Gone(Exception):
    """The browser does not answer. The message is for the model."""


def edge() -> Path | None:
    return next((p for p in (Path(os.environ.get(v, "")) / "Microsoft/Edge/Application/msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles")) if p.exists()), None)


class _Socket:
    """As much of a WebSocket as this needs."""

    def __init__(self, port: int, path: str):
        self._socket = socket.create_connection(("127.0.0.1", port), 10)
        key = base64.b64encode(os.urandom(16)).decode()
        self._socket.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        self._rest = b""
        while b"\r\n\r\n" not in self._rest:
            self._rest += self._more()
        head, self._rest = self._rest.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise Gone("The browser refused the connection.")

    def _more(self) -> bytes:
        data = self._socket.recv(1 << 16)
        if not data:
            raise Gone("The browser has closed.")
        return data

    def _take(self, count: int) -> bytes:
        while len(self._rest) < count:
            self._rest += self._more()
        data, self._rest = self._rest[:count], self._rest[count:]
        return data

    def send(self, text: str, kind: int = 1) -> None:
        data, mask = text.encode(), os.urandom(4)
        size = bytes([0x80 | len(data)]) if len(data) < 126 else b"\xfe" + struct.pack(">H", len(data)) if len(data) < 65536 else b"\xff" + struct.pack(">Q", len(data))
        whole = (mask * (len(data) // 4 + 1))[: len(data)]
        self._socket.sendall(bytes([0x80 | kind]) + size + mask + (int.from_bytes(data, "big") ^ int.from_bytes(whole, "big")).to_bytes(len(data), "big"))

    def receive(self, patience: float) -> str | None:
        """The next message, or None if none comes in time."""
        parts = b""
        while True:
            self._socket.settimeout(patience if not parts and not self._rest else 10)
            try:
                first, second = self._take(2)
            except TimeoutError:
                return None
            self._socket.settimeout(10)
            size = second & 0x7F
            size = struct.unpack(">H", self._take(2))[0] if size == 126 else struct.unpack(">Q", self._take(8))[0] if size == 127 else size
            data = self._take(size)
            if first & 0x0F == 8:
                raise Gone("The browser has closed.")
            if first & 0x0F == 9:
                self.send(data.decode("latin-1"), 10)
                continue
            parts += data
            if first & 0x80:
                return parts.decode("utf-8", "replace")

    def close(self) -> None:
        self._socket.close()


_FIND = r"""(words) => {
  const plain = t => (t || '').replace(/\s+/g, ' ').trim().toLowerCase(), want = plain(words);
  const seen = e => { const b = e.getBoundingClientRect(), s = getComputedStyle(e); return b.width > 1 && b.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  try { if (/^[#.\[]|^[a-z]+[#.\[ >]/i.test(words)) { const all = [...document.querySelectorAll(words)], e = all.find(seen) || all[0]; if (e) return e; } } catch (_) {}
  const names = e => [e.getAttribute('aria-label'), e.placeholder, e.title, e.name, e.id, e.alt, e.labels && e.labels[0] && e.labels[0].innerText, e.type === 'submit' ? e.value : '', e.innerText].map(plain).filter(Boolean);
  const all = [...document.querySelectorAll('button,a,input,textarea,select,summary,label,[role],[onclick],[tabindex],[contenteditable],[draggable=true]')].filter(seen);
  const top = [...document.querySelectorAll('dialog[open],[role=dialog],[aria-modal=true]')].filter(seen).pop();
  for (const some of top ? [all.filter(e => top.contains(e)), all] : [all])
    for (const fits of [n => n === want, n => n.startsWith(want), n => n.includes(want)])
      { const e = some.find(e => names(e).some(fits)); if (e) return e; }
  return [...document.querySelectorAll('body *')].filter(e => seen(e) && plain(e.innerText).includes(want)).pop() || null;
}"""

# What a careful eye would find: measured, so that nobody has to see it in a small picture
_SEEN = "(e => { const b = e.getBoundingClientRect(), s = getComputedStyle(e); return b.width > 1 && b.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; })"
_NAME = r"(e => '<' + e.tagName.toLowerCase() + '> \"' + (e.innerText || e.getAttribute('aria-label') || e.title || e.value || '').replace(/\s+/g, ' ').trim().slice(0, 40) + '\"')"
_PRESS = "button,a[href],[role=button],[role=tab]"
_AUDIT = r"""() => {
  const out = [], wide = document.documentElement.clientWidth, seen = e => { const b = e.getBoundingClientRect(), s = getComputedStyle(e); return b.width > 0 && b.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  const name = e => { const t = (e.innerText || e.alt || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 40); return '<' + e.tagName.toLowerCase() + (e.id ? '#' + e.id : typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/)[0] : '') + '>' + (t ? ' "' + t + '"' : '') + (e.closest('footer') ? ' in the footer' : e.closest('header,nav') ? ' in the header' : ''); };
  const all = [...document.querySelectorAll('body *')].filter(seen), say = (what, some) => { if (some.length) out.push(what + ': ' + [...new Set(some.map(name))].slice(0, 5).join(', ') + (some.length > 5 ? ' and ' + (some.length - 5) + ' more' : '')); };
  if (document.documentElement.scrollWidth > wide + 2) {
    const clipped = e => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) if (/hidden|auto|scroll|clip/.test(getComputedStyle(p).overflowX)) return true; return false; };
    say('The page is ' + (document.documentElement.scrollWidth - wide) + ' px too wide and scrolls sideways. These stick out', all.filter(e => e.getBoundingClientRect().right > wide + 2 && !clipped(e)));
  }
  say('Pictures that did not load', [...document.images].filter(i => i.complete && !i.naturalWidth));
  const own = e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
  const rgb = c => { const m = c.match(/^rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?/); return m ? [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]] : null; };
  const light = c => { const f = v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const back = e => { for (let p = e; p; p = p.parentElement) { const s = getComputedStyle(p), c = rgb(s.backgroundColor); if (s.backgroundImage !== 'none' || s.backdropFilter && s.backdropFilter !== 'none' || !c || c[3] > 0 && c[3] < 0.95) return null; if (c[3] >= 0.95) return c; } return [255, 255, 255, 1]; };
  const texts = all.filter(e => own(e) && !e.closest('svg'));
  say('Text that is hard to read against its background', texts.filter(e => { const s = getComputedStyle(e), c = rgb(s.color), b = back(e); if (!c || !b || c[3] < 0.95 || s.webkitTextFillColor !== s.color) return false; const [x, y] = [light(c), light(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) < (parseFloat(s.fontSize) >= 24 ? 2.6 : 3.6); }));
  say('Advice: text smaller than 11 px', texts.filter(e => parseFloat(getComputedStyle(e).fontSize) < 11));
  say('Text that is cut off', texts.filter(e => { const s = getComputedStyle(e); return s.overflowX === 'hidden' && s.textOverflow !== 'ellipsis' && !s.webkitLineClamp.match(/\d/) && e.scrollWidth > e.clientWidth + 3; }));
  const press = all.filter(e => e.matches('button,a[href],[role=button],input[type=submit]'));
  say('The upper or lower ends of these letters are cut off, because the box around them hides what sticks out (give it padding-block .15em and the same negative margin)', texts.filter(e => { const size = parseFloat(getComputedStyle(e).fontSize); if (size < 30) return false; for (let p = e, n = 0; p && n < 3; p = p.parentElement, n++) { const s = getComputedStyle(p), b = p.getBoundingClientRect(); if (/hidden|clip/.test(s.overflowY) && b.height < size * 1.18 * Math.max(1, Math.round(b.height / size))) return true; } return false; }));
  say('Text of which only a few letters are left', texts.filter(e => { const s = getComputedStyle(e); return s.textOverflow === 'ellipsis' && s.overflowX !== 'visible' && e.scrollWidth > e.clientWidth * 1.7 && e.clientWidth < 120; }));
  say('Buttons and links without a name', press.filter(e => !(e.innerText || '').trim() && !e.getAttribute('aria-label') && !e.title && !e.value && !e.querySelector('img[alt]:not([alt=""]),svg title')));
  if (wide < 500) say('Advice: too small for a finger (under 32 px)', press.filter(e => { const b = e.getBoundingClientRect(); return b.height < 32 && getComputedStyle(e).display !== 'inline'; }));
  say('Links that lead nowhere', press.filter(e => e.tagName === 'A' && (/^#[^/!]/.test(e.getAttribute('href')) && !document.getElementById(decodeURIComponent(e.getAttribute('href').slice(1))) && !e.onclick)));
  const mid = press.filter(e => { const b = e.getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2; if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false; const t = document.elementFromPoint(x, y); return t && t !== e && !e.contains(t) && !t.contains(e) && getComputedStyle(e).pointerEvents !== 'none'; });
  if (!document.querySelector('dialog[open],[aria-modal=true]')) say('Covered by something else, so they cannot be clicked', mid);
  if (!document.body.innerText.trim() && !document.querySelector('canvas,svg,img')) out.push('The page is empty.');
  if (!document.querySelector('meta[name=viewport]')) out.push('There is no <meta name="viewport">, so a phone shows it tiny.');
  return out;
}"""
_TEXT = "document.body ? document.body.innerText.slice(0, 20000) : ''"
_CONTENT = "document.body.innerText + scrollX + ',' + scrollY + location.pathname + [...document.querySelectorAll('body *')].filter(e => e.offsetParent).length"
_STATE = "(() => { let h = 0; const t = document.documentElement.outerHTML + [...document.querySelectorAll('input,textarea,select')].map(e => e.value + e.checked).join('|') + scrollX + ',' + scrollY + location.href.replace(/#$/, ''); for (let i = 0; i < t.length; i++) h = (h * 31 + t.charCodeAt(i)) | 0; return h; })()"
KEYS = {"enter": ("Enter", 13, "\r"), "escape": ("Escape", 27, ""), "tab": ("Tab", 9, ""), "space": (" ", 32, " "), "backspace": ("Backspace", 8, ""), "delete": ("Delete", 46, ""), "left": ("ArrowLeft", 37, ""), "up": ("ArrowUp", 38, ""),
        "right": ("ArrowRight", 39, ""), "down": ("ArrowDown", 40, "")}


class Browser:
    """One page in Edge without a window."""

    def __init__(self, folder: Path, flags: list[str], stop: threading.Event):
        """folder is for its files and is thrown away by the caller."""
        self._stop, self._number, self.errors, self.dialogs = stop, 0, [], []
        self._process = subprocess.Popen([str(edge()), "--headless=new", "--remote-debugging-port=0", "--remote-allow-origins=http://127.0.0.1", f"--user-data-dir={folder / 'profile'}", *flags, "about:blank"],
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        self._socket: _Socket | None = None
        try:
            told, until = folder / "profile" / "DevToolsActivePort", time.monotonic() + 20
            while True:
                lines = told.read_text().splitlines() if told.exists() else []
                if len(lines) > 1:
                    break
                if time.monotonic() > until or stop.wait(0.05):
                    raise Gone("The browser did not start.")
            self._socket = _Socket(int(lines[0]), lines[1])
            self._session = ""
            page = next(t["targetId"] for t in self.call("Target.getTargets")["targetInfos"] if t["type"] == "page")
            self._session = self.call("Target.attachToTarget", targetId=page, flatten=True)["sessionId"]
            for part in ("Page", "Runtime", "Log", "Network"):
                self.call(f"{part}.enable")
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        if self._socket:
            self._socket.close()
        subprocess.run(["taskkill", "/PID", str(self._process.pid), "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)

    def call(self, method: str, **parameters) -> dict:
        self._number += 1
        number, until = self._number, time.monotonic() + 20
        self._socket.send(json.dumps({"id": number, "method": method, "params": parameters, **({"sessionId": self._session} if self._session else {})}))
        while time.monotonic() < until and not self._stop.is_set():
            if (text := self._socket.receive(0.5)) is None:
                continue
            answer = json.loads(text)
            if answer.get("id") == number:
                if "error" in answer:
                    raise Gone(answer["error"].get("message", "The browser reported a problem."))
                return answer.get("result", {})
            self._heard(answer)
        raise Gone("The work was stopped." if self._stop.is_set() else "The page does not answer. A script may run in an endless loop.")

    def wait(self, seconds: float) -> None:
        until = time.monotonic() + seconds
        while (left := until - time.monotonic()) > 0 and not self._stop.is_set():
            if text := self._socket.receive(min(left, 0.25)):
                self._heard(json.loads(text))

    def _heard(self, event: dict) -> None:
        about, what = event.get("params", {}), event.get("method", "")
        if what == "Runtime.exceptionThrown":
            details = about["exceptionDetails"]
            text = (details.get("exception") or {}).get("description") or details.get("text", "")
            self._fault(text.split("\n    at ")[0], details.get("url", ""), details.get("lineNumber", 0) + 1)
        elif what == "Runtime.consoleAPICalled" and about.get("type") in ("error", "assert"):
            frame = ((about.get("stackTrace") or {}).get("callFrames") or [{}])[0]
            self._fault(" ".join(str(a.get("value", a.get("description", ""))) for a in about["args"]), frame.get("url", ""), frame.get("lineNumber", -1) + 1)
        elif what == "Log.entryAdded" and about["entry"].get("level") == "error":
            self._fault(about["entry"]["text"], about["entry"].get("url", ""), about["entry"].get("lineNumber", -1) + 1)
        elif what == "Page.javascriptDialogOpening":
            self.dialogs.append(f"{about.get('type')}: {about.get('message', '')[:200]}")
            self._number += 1  # nobody waits for the answer to this one
            self._socket.send(json.dumps({"id": self._number, "method": "Page.handleJavaScriptDialog", "params": {"accept": True, "promptText": about.get("defaultPrompt") or "Test"}, "sessionId": self._session}))

    def _fault(self, text: str, url: str, line: int) -> None:
        where = f" ({url.rsplit('/', 1)[-1][:60]}{f', line {line}' if line > 0 else ''})" if url else ""
        said = f"{text.strip()[:300]}{where}"
        if said not in self.errors and "favicon" not in said:
            self.errors.append(said)

    def run(self, code: str):
        answer = self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True, userGesture=True)
        if details := answer.get("exceptionDetails"):
            raise Gone(((details.get("exception") or {}).get("description") or details.get("text", ""))[:300])
        return answer.get("result", {}).get("value")

    def size(self, wide: int, high: int) -> None:
        self.call("Emulation.setDeviceMetricsOverride", width=wide, height=high, deviceScaleFactor=1, mobile=wide < 600)

    def open(self, address: str) -> None:
        self.call("Page.navigate", url=address)
        until = time.monotonic() + 8
        while time.monotonic() < until and self.run("document.readyState") != "complete":
            self.wait(0.1)
        self.wait(1.2)  # what moves in at the beginning

    def shot(self) -> bytes:
        return base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"])

    def audit(self) -> list[str]:
        return self.run(f"({_AUDIT})()") or []

    def press_all(self, most: int = 18) -> list[str]:
        """Press every button and link once, each on a fresh page. Those with which nothing happens."""
        address, dead = self.run("location.href"), []
        names = self.run(f"(() => {{ window.scrollTo(0, 0); const seen = {_SEEN}, name = {_NAME}; return [...document.querySelectorAll({_PRESS!r})].filter(seen).map(name); }})()") or []
        first, tried = {n: i for i, n in reversed(list(enumerate(names)))}, 0
        for name, index in sorted(first.items(), key=lambda pair: pair[1]):
            if tried == most or self._stop.is_set():
                break
            tried += 1
            before, shot, faults, content = self.state(), self.shot(), len(self.errors), self.run(_CONTENT)
            what = self.run(f"(() => {{ const e = [...document.querySelectorAll({_PRESS!r})].filter({_SEEN})[{index}]; if (!e || e.disabled || e.getAttribute('aria-current') || e.getAttribute('aria-pressed') === 'true' || e.getAttribute('aria-selected') === 'true' || /^(https?|mailto|tel):/.test(e.getAttribute('href') || '') || /(^| )(active|selected|current)( |$)/.test(e.className)) return ''; e.click(); return 'pressed'; }})()")
            if what != "pressed":
                continue
            self.wait(0.35)
            if self.state() == before and self.shot() == shot:
                self.wait(0.5)
                if self.state() == before and self.shot() == shot:
                    dead.append(name + (f" ({self.errors[-1]})" if len(self.errors) > faults else ""))
                    continue
            if len(self.errors) > faults:
                dead.append(f"{name} ({self.errors[-1]})")
            elif name.startswith("<a>") and self.run(_CONTENT) == content:
                dead.append(f"{name} (only its own highlight changes, the content stays the same)")
            self.run("try { localStorage.clear(); sessionStorage.clear() } catch (_) {}")
            self.call("Page.navigate", url="about:blank")
            self.call("Page.navigate", url=address)
            self.wait(0.9)
        return dead

    def height(self) -> int:
        return int(self.run("document.documentElement.scrollHeight") or 0)

    def scroll(self, y: int) -> None:
        self.run(f"window.scrollTo({{top: {int(y)}, behavior: 'instant'}})")

    def reveal(self) -> None:
        """Go down the page once, as a reader does, so that what comes in while scrolling is there."""
        high, step = self.height(), int(self.run("innerHeight") or 800)
        for y in range(0, min(high, step * 14), max(200, step * 2 // 3)):
            self.scroll(y)
            self.wait(0.15)
        self.wait(0.5)

    # What a user does

    def _spot(self, words: str) -> tuple[float, float]:
        found = self.run(f"(() => {{ const e = ({_FIND})({json.dumps(words)}); if (!e) return null; e.scrollIntoView({{block: 'center', behavior: 'instant'}}); const b = e.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }})()")
        if not found:
            raise Gone(f'there is nothing called "{words}" on the page')
        return found[0], found[1]

    def _mouse(self, kind: str, x: float, y: float, **more) -> None:
        self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, **more)

    def click(self, words: str, count: int = 1) -> None:
        x, y = self._spot(words)
        self._mouse("mouseMoved", x, y)
        for n in range(1, count + 1):
            self._mouse("mousePressed", x, y, button="left", clickCount=n)
            self._mouse("mouseReleased", x, y, button="left", clickCount=n)

    def drag(self, words: str, to: str) -> None:
        self.run(f"""(() => {{ const a = ({_FIND})({json.dumps(words)}), b = ({_FIND})({json.dumps(to)}); if (!a || !b) throw new Error('not found: ' + (a ? {json.dumps(to)} : {json.dumps(words)}));
          const from = a.closest('[draggable=true]') || a, data = new DataTransfer(), at = e => {{ const r = e.getBoundingClientRect(); return {{bubbles: true, cancelable: true, dataTransfer: data, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2}}; }};
          for (const [e, n] of [[from, 'dragstart'], [b, 'dragenter'], [b, 'dragover'], [b, 'drop'], [from, 'dragend']]) e.dispatchEvent(new DragEvent(n, at(e))); }})()""")

    def write(self, text: str, into: str) -> None:
        if self.run(f"""(() => {{ const e = ({_FIND})({json.dumps(into)}); if (!e) throw new Error('there is no field called ' + {json.dumps(into)});
          const f = e.matches('input,textarea,select,[contenteditable]') ? e : e.control || e.querySelector('input,textarea,select'); if (!f) throw new Error(({json.dumps(into)}) + ' is no field'); f.scrollIntoView({{block: 'center'}}); f.focus();
          if (f.tagName === 'SELECT') {{ const o = [...f.options].find(o => o.text.toLowerCase().includes({json.dumps(text.lower())}) || o.value === {json.dumps(text)}); if (!o) throw new Error('no such choice'); f.value = o.value; f.dispatchEvent(new Event('input', {{bubbles: true}})); f.dispatchEvent(new Event('change', {{bubbles: true}})); return true; }}
          if (/^(date|time|month|week|color|range|datetime-local)$/.test(f.type)) {{ Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(f, {json.dumps(text)}); f.dispatchEvent(new Event('input', {{bubbles: true}})); f.dispatchEvent(new Event('change', {{bubbles: true}})); return true; }}
          if (f.select) f.select(); return false; }})()"""):
            return
        self.call("Input.insertText", text=text)

    def press(self, key: str) -> None:
        held = 0
        *with_, last = re.split(r"\s*\+\s*", key.strip()) if len(key.strip()) > 1 else [key.strip()]
        for one in with_:
            held |= {"alt": 1, "ctrl": 2, "control": 2, "cmd": 4, "meta": 4, "shift": 8}.get(one.lower(), 0)
        name, code, text = KEYS.get(last.lower(), (last, ord(last.upper()[0]) if last else 0, last if len(last) == 1 and not held & 7 else ""))
        about = {"key": name, "code": name if len(name) > 1 else f"Key{name.upper()}" if name.isalpha() else name, "windowsVirtualKeyCode": code, "modifiers": held}
        self.call("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **about, **({"text": text} if text else {}))
        self.call("Input.dispatchKeyEvent", type="keyUp", **about)

    def state(self) -> int:
        return self.run(_STATE)

    def text(self) -> str:
        return self.run(_TEXT) or ""


_STEP = [(re.compile(words, re.I | re.S), name) for name, words in {
    "write": r"(?:type|write|enter|fill|choose|select)\s+(.+?)\s+(?:into|in|for|from)\s+(.+)", "click": r"(?:click|press the button|tap)(?: on)?\s+(.+)", "double": r"double[- ]?click(?: on)?\s+(.+)", "hover": r"hover(?: over)?\s+(.+)",
    "drag": r"drag\s+(.+?)\s+(?:to|onto|into)\s+(.+)", "press": r"(?:press|key)\s+(.+)", "gone": r"(?:not see|gone|see no|expect no)\s+(.+)", "see": r"(?:see|expect|check for)\s+(.+)", "wait": r"wait\s*([\d.]*).*", "scroll": r"scroll(?: to)?\s*(.*)",
    "reload": r"(?:reload|refresh)()", "phone": r"(?:phone|mobile)()", "desktop": r"(?:desktop)()", "picture": r"(?:picture|screenshot|look)\s*(.*)", "script": r"(?:run|eval|js)[: ]\s*(.+)"}.items()]


def _bare(words: str) -> str:
    return words.strip().strip("\"'`“”").strip()


def follow(browser: Browser, steps: str, keep: Callable[[str], None]) -> tuple[list[str], int]:
    """Do what the steps say, one on each line. (what came of each, how many went wrong). keep(name) takes a picture."""
    told = []
    for number, line in enumerate(listed(steps, slashes=True)[:30], 1):
        name, m = next(((n, found) for words, n in _STEP if (found := words.fullmatch(line))), ("", None))
        before, faults, dialogs, said = browser.state(), len(browser.errors), len(browser.dialogs), ""
        if name in ("click", "double"):  # the look under the mouse is not what the click does
            try:
                browser._mouse("mouseMoved", *browser._spot(_bare(m[1])))
                browser.wait(0.35)
                before = browser.state()
            except Gone:
                pass
        shot = browser.shot() if name in ("click", "double", "press", "drag") else b""
        try:
            if not m:
                raise Gone("not understood. Use click, type ... into ..., press, see, not see, drag ... to ..., scroll to, hover, wait, reload, phone, desktop, picture")
            one, two = _bare(m[1] or ""), _bare(m[2]) if m.lastindex and m.lastindex > 1 else ""
            if name == "write":
                browser.write(one, two)
            elif name in ("click", "double"):
                browser.click(one, 2 if name == "double" else 1)
            elif name == "hover":
                browser._mouse("mouseMoved", *browser._spot(one))
            elif name == "drag":
                browser.drag(one, two)
            elif name == "press":
                browser.press(one)
            elif name == "wait":
                browser.wait(min(float(one or 1), 15))
            elif name == "scroll":
                browser.scroll(browser.height()) if one.lower() in ("bottom", "the bottom", "end", "down", "") else browser.scroll(0) if one.lower() in ("top", "the top") else browser._spot(one)
            elif name == "reload":
                browser.call("Page.reload")
                browser.wait(1.5)
            elif name in ("phone", "desktop"):
                browser.size(*((390, 844) if name == "phone" else (1280, 800)))
            elif name == "script":
                said = f": {json.dumps(browser.run(one), ensure_ascii=False)[:300]}"
            if name not in ("see", "gone", "wait", "script", "picture"):
                browser.wait(0.45)
            if name in ("see", "gone"):
                until, want = time.monotonic() + 1.5, re.sub(r"\s+", " ", one).lower()
                while (want in re.sub(r"\s+", " ", browser.text()).lower()) != (name == "see"):
                    if time.monotonic() > until:
                        raise Gone("it is not on the page" if name == "see" else "it is still on the page")
                    browser.wait(0.2)
            if name == "picture":
                keep(one or f"after step {number}")
            if name in ("click", "double", "press", "drag") and browser.state() == before and len(browser.dialogs) == dialogs:
                browser.wait(0.6)
                if browser.state() == before and browser.shot() == shot:
                    said = ", but nothing on the page changed" if name != "press" else ": ok, though nothing on the page changed by it"
        except Gone as error:
            said = f": FAILED, {error}"
        if len(browser.dialogs) > dialogs:
            said += f" ({browser.dialogs[-1]}, answered with OK)"
        if len(browser.errors) > faults:
            said = f"{said} ERROR: {'; '.join(browser.errors[faults:])}"
        told.append(f"{number}. {line[:120]}{said or ': ok'}")
    return told, sum("FAILED" in t or "ERROR" in t or ", but nothing on the page changed" in t for t in told)
