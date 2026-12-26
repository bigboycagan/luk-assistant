"""Open useful pages when the user starts something new."""
import re
import webbrowser
from urllib.parse import quote_plus

SOFTWARE = re.compile(r"\b(games?|apps?|applications?|websites?|web ?sites?|programs?|scripts?|bots?|mods?|plugins?|extensions?|software|"
                      r"calculators?|python|javascript|unity|roblox|godot|code|coding|programming)\b", re.I)


def pages(topic: str) -> list[tuple[str, str]]:
    """(what it is, address). Search pages only, because they exist for every topic."""
    q = quote_plus(topic)
    third = (("projects on GitHub", f"https://github.com/search?q={q}&type=repositories&s=stars&o=desc") if SOFTWARE.search(topic)
             else ("discussions on Reddit", f"https://www.reddit.com/search/?q={q}"))
    return [("a web search", f"https://www.google.com/search?q={quote_plus('how to ' + topic)}"),
            ("video tutorials", f"https://www.youtube.com/results?search_query={quote_plus('how to ' + topic)}"), third]


def research_topic(topic: str) -> str:
    topic = re.sub(r"^(how to|about) ", "", topic.strip(), flags=re.I)
    found = pages(topic)
    # GitHub finds nothing for "make a snake game", only for "snake game"
    subject = re.sub(r"^(?:make|build|create|write|code|program|develop|design|learn|start)(?: (?:a|an|my|the|some|own))* ", "", topic, flags=re.I)
    for name, address in found:
        webbrowser.open(address.replace(quote_plus(topic), quote_plus(subject)) if "how+to" not in address else address)
    return f"I've opened {found[0][0]}, {found[1][0]} and {found[2][0]} on that."
