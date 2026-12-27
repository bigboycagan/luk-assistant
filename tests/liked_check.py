"""Shuffling the Liked Songs in the real Spotify app, silently: Windows is muted for these seconds and put back afterwards.   python tests/liked_check.py [times]"""
import asyncio
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, ".")
sys.stdout.reconfigure(encoding="utf-8")
from pycaw.pycaw import AudioUtilities  # noqa: E402

from app.tools.apps import Apps  # noqa: E402
from app.tools.media import Media  # noqa: E402
from app.tools.screen import Screen  # noqa: E402

speakers = AudioUtilities.GetSpeakers().EndpointVolume
muted, media, pool = speakers.GetMute(), Media(Apps(), Screen(None)), ThreadPoolExecutor(1)
logging.basicConfig(level=logging.INFO)


async def shuffled():
    session = await media._spotify_session()
    return session.get_playback_info().is_shuffle_active if session else None


print("before:", asyncio.run(media._spotify_now()), "shuffle", asyncio.run(shuffled()))
try:
    speakers.SetMute(1, None)
    for _ in range(int(sys.argv[1]) if len(sys.argv) > 1 else 1):
        begun = time.perf_counter()
        try:
            print(pool.submit(media.play_liked).result(), end=" ")
        except Exception as error:
            print("FAILED", error, end=" ")
        print(f"({time.perf_counter() - begun:.1f} s)", asyncio.run(media._spotify_now()), "shuffle", asyncio.run(shuffled()), flush=True)
finally:
    try:
        time.sleep(0.5)
        if (asyncio.run(media._spotify_now()) or ("", False))[1]:
            media.control("pause")
        time.sleep(1)
    finally:
        print("at the end:", asyncio.run(media._spotify_now()))
        speakers.SetMute(muted, None)
