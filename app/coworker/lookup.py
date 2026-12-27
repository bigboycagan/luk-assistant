"""What Mark looks up on the internet: documentation, answers and packages, from services that are open to programs.

Only the search words and the address of a page leave the PC. What comes back is text of others, and the desk marks it as such."""
import html
import io
import json
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import httpx

from app.tools.briefs import _AGENT, Researcher, Source, _public

SITES = {"code": "stackoverflow", "games": "gamedev", "windows": "superuser"}
_LINK = re.compile(r"https?://[^\s\"'<>)\]}]+")
MOST = 2_000_000  # bytes of one page


class _Page(HTMLParser):
    """The words of a page. Unlike in a research brief, code and short lines count here."""

    SKIP = {"script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg", "button"}
    BLOCKS = {"p", "li", "h1", "h2", "h3", "h4", "td", "th", "tr", "dt", "dd", "blockquote", "div", "br", "section", "article"}

    def __init__(self):
        super().__init__()
        self.parts, self._line, self._skip, self._code = [], "", 0, 0

    def handle_starttag(self, tag, _attrs):
        self._skip += tag in self.SKIP
        if tag == "pre":
            self._end()
            self._code += 1
        elif tag in self.BLOCKS and not self._code:
            self._end()

    def handle_endtag(self, tag):
        self._skip = max(0, self._skip - (tag in self.SKIP))
        if tag == "pre" and self._code:
            self.parts.append(f"```\n{self._line.strip()}\n```")
            self._line, self._code = "", self._code - 1
        elif tag in self.BLOCKS and not self._code:
            self._end()

    def handle_data(self, data):
        if not self._skip:
            self._line += data

    def _end(self):
        if line := re.sub(r"\s+", " ", self._line).strip():
            self.parts.append(line)
        self._line = ""


def words_of(source: str) -> str:
    page = _Page()
    page.feed(source)
    page._end()
    return "\n".join(p for i, p in enumerate(page.parts) if i == 0 or p != page.parts[i - 1])


def links(text: str) -> set[str]:
    return {m.rstrip(".,;:") for m in _LINK.findall(text)}


def _mdn(web: httpx.Client, query: str) -> list[Source]:
    hits = web.get("https://developer.mozilla.org/api/v1/search", params={"q": query, "locale": "en-US"})
    hits.raise_for_status()
    return [Source(h["title"], "MDN", "https://developer.mozilla.org" + h["mdn_url"], h.get("summary", "")) for h in hits.json()["documents"][:4]]


def _github(web: httpx.Client, query: str) -> list[Source]:
    hits = web.get("https://api.github.com/search/repositories", params={"q": query, "per_page": 4})
    hits.raise_for_status()
    return [Source(h["full_name"], f"GitHub, {h['stargazers_count']} stars", h["html_url"], h.get("description") or "") for h in hits.json()["items"]]


def _npm(web: httpx.Client, query: str) -> list[Source]:
    hits = web.get("https://registry.npmjs.org/-/v1/search", params={"text": query, "size": 3})
    hits.raise_for_status()
    return [Source(f"{h['package']['name']} {h['package']['version']}", "npm", f"https://www.npmjs.com/package/{h['package']['name']}", h["package"].get("description") or "") for h in hits.json()["objects"]]


def _pypi(web: httpx.Client, query: str) -> list[Source]:
    """PyPI has no search for programs, but it answers for an exact name."""
    if not re.fullmatch(r"[\w.-]{2,60}", query.strip()):
        return []
    hit = web.get(f"https://pypi.org/pypi/{query.strip()}/json")
    if hit.status_code != 200:
        return []
    info = hit.json()["info"]
    return [Source(f"{info['name']} {info['version']}", "PyPI", info["package_url"], info.get("summary") or "")]


def search(query: str, about: str = "code") -> list[Source]:
    """The best few of each service. A service that does not answer is left out."""
    jobs = [lambda w: Researcher._answers(w, query, SITES.get(about, "stackoverflow")), lambda w: _mdn(w, query), lambda w: _github(w, query), lambda w: _pypi(w, query),
            lambda w: _npm(w, query), lambda w: Researcher._summary(w, query), lambda w: Researcher._news(w, query)]
    found: dict[str, Source] = {}
    with httpx.Client(headers=_AGENT, timeout=12, follow_redirects=True) as web, ThreadPoolExecutor(len(jobs)) as pool:
        for job in [pool.submit(job, web) for job in jobs]:
            try:
                found.update({s.url: s for s in job.result() if s.url and s.url not in found})
            except (httpx.HTTPError, KeyError, ValueError, TypeError):
                continue
    return list(found.values())


def _served(web: httpx.Client, url: str) -> str:
    """Two sites have a service of their own for programs, and want it to be used in place of their pages."""
    if m := re.match(r"https://(stackoverflow|superuser|gamedev\.stackexchange)\.com/(?:questions|q)/(\d+)", url):
        api, site = f"https://api.stackexchange.com/2.3/questions/{m[2]}", {"site": m[1].split(".")[0], "filter": "withbody"}
        asked, answers = web.get(api, params=site), web.get(f"{api}/answers", params={**site, "sort": "votes", "pagesize": 3})
        asked.raise_for_status(), answers.raise_for_status()
        found = [f"QUESTION: {html.unescape(q['title'])}\n{words_of(q['body'])[:2500]}" for q in asked.json()["items"]]
        return "\n\n".join(found + [f"ANSWER with {a['score']} votes{', accepted' if a.get('is_accepted') else ''}:\n{words_of(a['body'])}" for a in answers.json()["items"]])
    if m := re.fullmatch(r"https://www\.npmjs\.com/package/((?:@[\w.-]+/)?[\w.-]+)", url):
        reply = web.get(f"https://registry.npmjs.org/{m[1].replace('/', '%2F')}")
        reply.raise_for_status()
        about = reply.json()
        return f"{about['name']} {about.get('dist-tags', {}).get('latest', '')}\n{about.get('description', '')}\n\n{about.get('readme', '')}"
    return ""


def page(url: str) -> str:
    """The text of a public page. Every step of a redirect has to be public too."""
    with httpx.Client(headers=_AGENT, timeout=15) as web:
        if text := _served(web, url):
            return text
        for _ in range(5):
            if not _public(url):
                raise ValueError("That address is not a public web page.")
            with web.stream("GET", url) as reply:
                if reply.is_redirect:
                    url = str(reply.next_request.url)
                    continue
                if reply.status_code != 200:
                    raise ValueError(f"The page answered with {reply.status_code}.")
                kind, body = reply.headers.get("content-type", ""), b""
                for piece in reply.iter_bytes():
                    body += piece
                    if len(body) > MOST:
                        break
                if "pdf" in kind:
                    return pdf(io.BytesIO(body))
                if not re.search(r"text|json|xml|javascript", kind):
                    raise ValueError("That is not a page of text.")
                text = body.decode(reply.encoding or "utf-8", "replace")
                return words_of(text) if "html" in kind else text
    raise ValueError("The page sends its visitors round in a circle.")


def pdf(file) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(file)
        pages = [f"[page {n}]\n{(p.extract_text() or '').strip()}" for n, p in enumerate(reader.pages[:200], 1)]
    except (PyPdfError, ValueError, KeyError, OSError) as error:
        raise ValueError(f"The PDF cannot be read: {error}") from error
    if not any(len(p.split("\n", 1)[1]) > 20 for p in pages):
        raise ValueError("The PDF holds only pictures of pages, so there is no text to read.")
    return "\n\n".join(pages)


def office(path: Path) -> str:
    """The words of a Word, Excel or PowerPoint file. These are packed XML files, and nothing in them is run."""
    def words(part, line: str, piece: str) -> list[str]:
        return ["".join(t.text or "" for t in row.iter() if t.tag.endswith(piece)) for row in part.iter() if row.tag.endswith(line)]

    try:
        with zipfile.ZipFile(path) as box:
            def part(name: str):
                if box.getinfo(name).file_size > 40 << 20:
                    raise ValueError("a part of it is too large")
                data = box.read(name)
                if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data:
                    raise ValueError("it is built in an unusual way")
                return ElementTree.fromstring(data)

            by_number = lambda n: int(re.search(r"(\d+)\.xml$", n)[1])  # noqa: E731
            if path.suffix.lower() == ".docx":
                return "\n".join(words(part("word/document.xml"), "}p", "}t"))
            if path.suffix.lower() == ".pptx":
                slides = sorted((n for n in box.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=by_number)
                return "\n\n".join(f"[slide {i}]\n" + "\n".join(filter(None, words(part(n), "}p", "}t"))) for i, n in enumerate(slides, 1))
            shared = words(part("xl/sharedStrings.xml"), "}si", "}t") if "xl/sharedStrings.xml" in box.namelist() else []
            told = []
            for i, name in enumerate(sorted((n for n in box.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)), key=by_number), 1):
                told.append(f"[sheet {i}]")
                for row in [r for r in part(name).iter() if r.tag.endswith("}row")][:3000]:
                    cells = []
                    for cell in (c for c in row if c.tag.endswith("}c")):
                        value = "".join(v.text or "" for v in cell.iter() if v.tag.endswith(("}v", "}t")))
                        cells.append(f"{cell.get('r', '')}={shared[int(value)] if cell.get('t') == 's' and value.isdigit() and int(value) < len(shared) else value}")
                    told.append(" | ".join(cells))
            return "\n".join(told)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, OSError) as error:
        raise ValueError(f"the Office file is broken: {error}") from error


def notebook(path: Path) -> str:
    """The cells of a Jupyter notebook, with what they printed."""
    parts = []
    for n, cell in enumerate(json.loads(path.read_text(encoding="utf-8")).get("cells", []), 1):
        said = "".join("".join(o.get("text") or (o.get("data") or {}).get("text/plain") or o.get("evalue") or "") for o in cell.get("outputs", []))
        parts.append(f"[cell {n}, {cell.get('cell_type')}]\n{''.join(cell.get('source', []))}" + (f"\n[output]\n{said[:1500]}" if said else ""))
    return "\n\n".join(parts)


def told(sources: list[Source]) -> str:
    return "\n".join(f"{s.title} ({s.where})\n  {s.url}\n  {html.unescape(re.sub(r'<[^>]+>', '', s.hint))[:200]}" for s in sources) or "Nothing found. Try fewer or other words."
