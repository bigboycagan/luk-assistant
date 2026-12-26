"""Songs from YouTube and Spotify, and control of whatever is playing in Windows."""
import asyncio
import json
import logging
import re
import time
import webbrowser
from urllib.parse import quote, quote_plus

import httpx
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Sessions
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status

from app.tools.base import ToolError

log = logging.getLogger("luk")
_BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "en-US,en;q=0.9"}
_VIDEO = re.compile(r'"videoRenderer":\{"videoId":"([\w-]{11})".{0,3000}?"title":\{"runs":\[\{"text":("(?:[^"\\]|\\.)*")\}', re.S)


def youtube_videos(query: str) -> list[tuple[str, str]]:
    """(id, title) of the videos YouTube finds, best first."""
    page = httpx.get("https://www.youtube.com/results?search_query=" + quote_plus(query), headers=_BROWSER,
                     follow_redirects=True, timeout=10)
    return [(m.group(1), json.loads(m.group(2))) for m in _VIDEO.finditer(page.text)]


def _short(title: str) -> str:
    """Drop what nobody says aloud, such as (Official Video)."""
    return re.sub(r"\s*[(\[|].*$", "", title).strip()[:70] or title[:70]


class Media:
    def __init__(self, apps, screen):
        self._apps, self._screen = apps, screen
        self._paused = ""  # the program LUK paused, so that it goes on and not another one

    def play_online(self, song: str, service: str) -> str:
        return self._spotify(song) if "spotify" in service.lower() else self._youtube(song)

    def _youtube(self, song: str) -> str:
        try:
            videos = youtube_videos(song)
        except httpx.HTTPError as error:
            raise ToolError("I can't reach YouTube at the moment.") from error
        if not videos:  # the page has changed or nothing fits: let the user choose
            webbrowser.open("https://www.youtube.com/results?search_query=" + quote_plus(song))
            return f"I've opened the YouTube results for {song}. Pick one there."
        video, title = videos[0]
        webbrowser.open(f"https://www.youtube.com/watch?v={video}")
        return f"Playing {_short(title)} on YouTube."

    def _spotify(self, song: str) -> str:
        if self._apps.find("spotify"):
            webbrowser.open("spotify:search:" + quote(song))
        else:
            webbrowser.open(f"https://open.spotify.com/search/{quote(song)}/tracks")
        before = self.now_playing()
        for _ in range(8):  # the page needs a few seconds before it has a play button
            time.sleep(1.5)
            if self._screen.press_play("spotify"):
                break
        else:
            return f"I've opened Spotify at {song}, but found no play button. You may need to sign in there."
        for _ in range(8):
            time.sleep(0.5)
            now = self.now_playing()
            if now and now != before:
                return f"Playing {_short(now)} on Spotify."
        return f"I pressed play on Spotify for {song}, but nothing has started. You may need to sign in there."

    # What Windows itself knows about players

    async def _session(self, playing: bool):
        manager = await Sessions.request_async()
        sessions = list(manager.get_sessions())
        active = [s for s in sessions if s.get_playback_info().playback_status == Status.PLAYING]
        if active or playing:
            return (active or [None])[0]
        paused = [s for s in sessions if s.get_playback_info().playback_status == Status.PAUSED]
        mine = [s for s in paused if s.source_app_user_model_id == self._paused]
        return (mine or [manager.get_current_session()] if mine or not paused else paused)[0]

    def now_playing(self) -> str | None:
        async def ask():
            if session := await self._session(playing=True):
                media = await session.try_get_media_properties_async()
                return f"{media.title} by {media.artist}" if media.artist else media.title
            return None

        return asyncio.run(ask())

    def control(self, action: str) -> str:
        action = action.lower().strip()
        methods = {"pause": "try_pause_async", "play": "try_play_async", "next": "try_skip_next_async",
                   "previous": "try_skip_previous_async"}
        if action not in methods:
            raise ToolError("I can pause, play, or go to the next or previous track.")

        async def do():
            session = await self._session(playing=action == "pause")
            if session and action == "pause":
                self._paused = session.source_app_user_model_id
            if not session:
                raise ToolError("Nothing is playing that I can control.")
            for _ in range(3):
                if await getattr(session, methods[action])():
                    return
                await asyncio.sleep(0.7)
            raise ToolError("The player won't let me do that just now. It may be showing an advertisement.")

        asyncio.run(do())
        return {"pause": "Paused.", "play": "Playing again.", "next": "Next track.", "previous": "Previous track."}[action]
