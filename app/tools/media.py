"""Songs from YouTube and Spotify, and control of whatever is playing in Windows."""
import asyncio
import datetime
import json
import logging
import os
import re
import time
import webbrowser
import winreg
from urllib.parse import quote, quote_plus

import httpx
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Sessions
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status

from app.tools import spotify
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


# Music without a name: "some music", "a mix"
_ANY_MUSIC = re.compile(r"(?:(?:my|some|a|an|the|any|me|random|shuffled?|good|spotify|liked|favou?rite|mixed)\s*)*"
                        r"(?:music\w*|songs?|tunes?|mix|shuffle|something|anything|playlist|spotify|random|liked|favou?rites)?", re.I)


def unnamed(wanted: str) -> bool:
    return bool(_ANY_MUSIC.fullmatch(wanted.strip(" .!?,").lower()))


class Media:
    def __init__(self, apps, screen):
        self._apps, self._screen = apps, screen
        self._track = self._title = ""  # what play_track started last
        self._paused = ""  # the program LUK paused, so that it goes on and not another one

    @property
    def usual(self) -> str:
        """Where a song plays if the user names no place."""
        return "spotify" if self.has_spotify() else "youtube"

    def place(self, wanted: str) -> str:
        """Spotify has songs only, so a video still comes from YouTube."""
        return "youtube" if re.search(r"\b(?:videos?\w*|clips?|klip\w*|trailer|fragman\w*|tutorial|gameplay|izle\w*|watch)\b", wanted, re.I) else self.usual

    def play_online(self, song: str, service: str) -> str:
        if "spotify" in service.lower() and unnamed(song):
            return self.play_liked()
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

    def hush_spotify(self, seconds: float = 30) -> None:
        """If Spotify begins after all, pause it."""
        async def pause() -> None:
            if (session := await self._spotify_session()) and session.get_playback_info().playback_status == Status.PLAYING:
                await session.try_pause_async()

        until = time.monotonic() + seconds
        while time.monotonic() < until:
            try:
                asyncio.run(pause())
            except OSError:
                return
            time.sleep(0.4)

    def play_liked(self) -> str:
        """The user's Liked Songs on Spotify, shuffled."""
        if not self.has_spotify():
            raise ToolError("The Spotify app is not installed, so I can't play your liked songs.")

        async def shuffle() -> bool:
            session = await self._spotify_session()
            return bool(session) and await session.try_change_shuffle_active_async(True)

        async def skip() -> None:
            if session := await self._spotify_session():
                await session.try_play_async()
                await session.try_skip_next_async()

        before, mixed = asyncio.run(self._spotify_now()), asyncio.run(shuffle())
        if not spotify.play_liked():
            raise ToolError("I found no play button for your liked songs. You may need to sign in to Spotify.")
        for step in range(30):
            time.sleep(0.3)
            now = asyncio.run(self._spotify_now())
            if now and all(now) and (not before or now[0] != before[0]):
                break
            if step == 6 and now and (not now[1] or before and now[0] == before[0]):  # it was in that list already: on to the next one
                asyncio.run(skip())
        else:
            raise ToolError("I pressed play on your liked songs, but nothing has started.")
        if not mixed and asyncio.run(shuffle()):  # Spotify was closed, so it began with the first song of the list
            asyncio.run(skip())
            time.sleep(1)
        now = asyncio.run(self._spotify_now())
        return f"Shuffling your liked songs, starting with {_short(now[0])}."

    def _spotify(self, song: str) -> str:
        if not self.has_spotify():
            webbrowser.open(f"https://open.spotify.com/search/{quote(song)}/tracks")
            return f"The Spotify app is not installed, so I've opened {song} on its website. Press play there."
        before = asyncio.run(self._spotify_now())
        if not (chosen := spotify.play(song)):
            return f"I've opened Spotify at {song}, but found no play button. You may need to sign in there."
        title, already = chosen
        for step in range(25):
            now = asyncio.run(self._spotify_now())
            # On the way there the app names the last song once more, so another title counts only after a while
            if now and all(now) and (spotify.same(now[0], title) or step > 12 and (already or not before or now[0] != before[0])):
                return f"Playing {_short(now[0])} on Spotify."
            time.sleep(0.3)
        return f"I pressed play on Spotify for {title}, but nothing has started. You may need to sign in there."

    @staticmethod
    def has_spotify() -> bool:
        """Whether the Spotify app is installed. It brings its own kind of link."""
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "spotify"))
            return True
        except OSError:
            return False

    def position(self) -> float | None:
        """How many seconds of its song the Spotify app has played."""
        async def ask():
            session = await self._spotify_session()
            if not session:
                return None
            line = session.get_timeline_properties()
            since = (datetime.datetime.now(datetime.timezone.utc) - line.last_updated_time).total_seconds()
            playing = session.get_playback_info().playback_status == Status.PLAYING
            return line.position.total_seconds() + (since if playing and 0 <= since < 3600 else 0)

        return asyncio.run(ask())

    def plays(self, title: str) -> bool:
        now = asyncio.run(self._spotify_now())
        return bool(now and now[1] and title and spotify.begins(now[0], title))

    def play_track(self, link: str, stop=lambda: False, title: str = "") -> str:
        """Play one song in the Spotify app, from its beginning. If it plays already, leave it alone. With its title, LUK can tell that
        it is this song that plays, and not still the last one."""
        track = re.search(r"track[:/](\w{22})", link)
        if not track:
            raise ToolError("That is not a link to a song on Spotify.")
        before = asyncio.run(self._spotify_now())
        if before == (self._title, True) and track[1] == self._track:
            if not title:
                return "Already playing."
        if before and track[1] == self._track and before[0] == self._title and asyncio.run(self._spotify_again()):
            return f"Playing {_short(self._title)} on Spotify."
        os.startfile(f"spotify:track:{track[1]}")
        running, patience = before is not None, 40
        if title:  # guests are waiting, and a file can take over
            patience = 16 if running else 30
        for step in range(patience):  # the app may have to start first
            time.sleep(0.5)
            if stop():
                return "Stopped."
            now = asyncio.run(self._spotify_now())
            if title and step == 7 and not (now and spotify.begins(now[0], title)):
                os.startfile(f"spotify:track:{track[1]}")  # the app was busy starting
            right = now and all(now) and (spotify.begins(now[0], title) if title else now != before or step > 4)
            if right:  # it plays, and its title is known
                self._track, self._title = track[1], now[0]
                return f"Playing {_short(now[0])} on Spotify."
            if step % 5 == 4:
                self._screen.press_play("spotify")
        raise ToolError("Spotify is open, but the song has not started. You may need to sign in there.")

    @staticmethod
    async def _spotify_session():
        manager = await Sessions.request_async()
        return next((s for s in manager.get_sessions() if "spotify" in s.source_app_user_model_id.lower()), None)

    async def _spotify_now(self) -> tuple[str, bool] | None:
        """(title, whether it plays) in the Spotify app."""
        if not (session := await self._spotify_session()):
            return None
        media = await session.try_get_media_properties_async()
        return media.title, session.get_playback_info().playback_status == Status.PLAYING

    async def _spotify_again(self) -> bool:
        session = await self._spotify_session()
        if not session:
            return False
        await session.try_change_playback_position_async(0)
        await session.try_play_async()
        for _ in range(8):  # only what it does counts, not what it promises
            await asyncio.sleep(0.25)
            if session.get_playback_info().playback_status == Status.PLAYING:
                return True
        return False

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

    def paused(self) -> bool:
        """LUK paused a player, and it still waits."""
        async def ask():
            manager = await Sessions.request_async()
            return any(s.source_app_user_model_id == self._paused and s.get_playback_info().playback_status == Status.PAUSED for s in manager.get_sessions())

        return bool(self._paused) and asyncio.run(ask())

    def film(self) -> bool:
        """Whether something other than the Spotify app plays. It may have people in it who talk."""
        async def ask():
            session = await self._session(playing=True)
            return bool(session) and "spotify" not in session.source_app_user_model_id.lower()

        return asyncio.run(ask())

    def control(self, action: str) -> str:
        action = action.lower().strip()
        methods = {"pause": "try_pause_async", "play": "try_play_async", "next": "try_skip_next_async",
                   "previous": "try_skip_previous_async", "toggle": "try_toggle_play_pause_async"}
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
        return {"pause": "Paused.", "play": "Playing again.", "next": "Next track.", "previous": "Previous track.", "toggle": "Done."}[action]
