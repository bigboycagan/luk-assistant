"""Open websites and searches."""
import re
import subprocess
import webbrowser
from urllib.parse import quote_plus, urlparse

from app.tools.base import ToolError

SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "reddit": "https://www.reddit.com", "wikipedia": "https://www.wikipedia.org",
    "twitch": "https://www.twitch.tv", "netflix": "https://www.netflix.com", "instagram": "https://www.instagram.com",
    "twitter": "https://x.com", "whatsapp": "https://web.whatsapp.com", "spotify": "https://open.spotify.com",
    "chatgpt": "https://chatgpt.com", "amazon": "https://www.amazon.com", "tiktok": "https://www.tiktok.com",
    "google maps": "https://maps.google.com", "maps": "https://maps.google.com", "google drive": "https://drive.google.com",
}


def site(name: str) -> str | None:
    """Turn a spoken site name or a domain into an address, or return None."""
    typed = name.strip().rstrip(".")
    name = typed.lower()
    if name in SITES:
        return SITES[name]
    name = re.sub(r"\s*\bdot\b\s*", ".", name)
    if re.fullmatch(r"(https?://)?([a-z0-9-]+\.)+[a-z]{2,}([/?#]\S*)?", name):
        if len(typed) == len(name) and (m := re.match(r"(?:https?://)?[^/?#]+", name)):
            name = m[0] + typed[m.end():]  # after the name of the site capitals matter: a video's address breaks without them
        return name if name.startswith("http") else f"https://{name}"
    return None


class Web:
    def __init__(self, browsers: dict[str, str], search_url: str):
        self._browsers, self._search = browsers, search_url

    def open_website(self, url: str) -> str:
        address = site(url)
        if not address:
            raise ToolError(f"{url} is not a web address I can open.")
        webbrowser.open(address)
        return f"Opening {urlparse(address).netloc.removeprefix('www.')}."

    def search_web(self, query: str) -> str:
        webbrowser.open(self._search + quote_plus(query))
        return f"Searching for {query}."

    def search_in_browser(self, query: str, browser: str) -> str:
        name = browser.lower().replace("browser", "").strip()
        if name == "youtube":
            webbrowser.open("https://www.youtube.com/results?search_query=" + quote_plus(query))
            return f"Searching YouTube for {query}."
        if name not in self._browsers:
            raise ToolError(f"I can't find a browser called {browser}.")
        subprocess.Popen([self._browsers[name], self._search + quote_plus(query)])
        return f"Searching for {query} in {name.title()}."
