"""The weather from Open-Meteo, which is free and needs no account. Only the city's name and position are sent."""
import logging
import re

import httpx

from app.memory.store import Store
from app.tools.base import ToolError

_SKY = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy", 51: "drizzle", 53: "drizzle", 55: "drizzle", 56: "freezing drizzle",
        57: "freezing drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow",
        77: "snow", 80: "showers", 81: "showers", 82: "heavy showers", 85: "snow showers", 86: "snow showers", 95: "thunderstorms", 96: "thunderstorms with hail",
        99: "thunderstorms with hail"}
ASK_CITY = "I don't know which city you live in, sir. Tell me once, such as: I live in London."


def _get(url: str, params: dict) -> httpx.Response:
    """One more try, because a single request sometimes gets lost."""
    try:
        return httpx.get(url, params=params, timeout=6)
    except httpx.HTTPError as error:
        logging.getLogger("luk").info("weather: %r, trying again", error)
        return httpx.get(url, params=params, timeout=6)


class Weather:
    def __init__(self, store: Store | None = None):
        self._home = store or Store("home", {})

    @property
    def city(self) -> str:
        return self._home.value.get("name", "")

    def _find(self, city: str) -> dict:
        city = re.sub(r"['’].*$", "", city.strip(" ."))
        try:
            found = _get("https://geocoding-api.open-meteo.com/v1/search", {"name": city, "count": 1, "language": "en"}).json().get("results")
        except (httpx.HTTPError, ValueError) as error:
            raise ToolError("I can't reach the weather service at the moment.") from error
        if not found:
            raise ToolError(f"I know no city called {city}, sir.")
        return {"name": found[0]["name"], "latitude": found[0]["latitude"], "longitude": found[0]["longitude"]}

    def live_in(self, city: str) -> str:
        self._home.set(self._find(city))
        return f"I've noted that you live in {self.city}."

    def tell(self, city: str = "", day: str = "today") -> str:
        """One or two sentences. city '' is home."""
        place = self._find(city) if city and city.lower() not in ("home", "here") else self._home.value
        if not place:
            raise ToolError(ASK_CITY)
        try:
            data = _get("https://api.open-meteo.com/v1/forecast", {
                "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 2, "current": "temperature_2m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"}).json()
            now, days = data["current"], data["daily"]
            index = 1 if day == "tomorrow" else 0
            low, high = round(days["temperature_2m_min"][index]), round(days["temperature_2m_max"][index])
            rain, sky = days["precipitation_probability_max"][index] or 0, _SKY.get(days["weather_code"][index], "mixed")
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise ToolError("I can't reach the weather service at the moment.") from error
        chance = f" The chance of rain is {rain} percent." if rain >= 30 else ""
        if index:
            return f"Tomorrow in {place['name']}: {sky}, between {low} and {high} degrees.{chance}"
        return f"In {place['name']} it is {round(now['temperature_2m'])} degrees and {_SKY.get(now['weather_code'], 'mixed')}, with a high of {high} today.{chance}"
