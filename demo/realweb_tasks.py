"""Tasks on real websites (no buying, posting or signing in). Tried in the walled test desktop before a demo on the real
desktop. Checks are loose; a person reads the outcome."""
from pathlib import Path

FOLDER = "OpenView-realweb"
MARKER = ".made-by-tandem"


def make_folder(home: Path) -> Path:
    d = home / FOLDER
    d.mkdir(exist_ok=True)
    (d / MARKER).write_text("")
    return d


def _file(name, *words):
    def check(d, r, posts):
        p = d / name
        return p.exists() and all(w.lower() in p.read_text(errors="replace").lower() for w in words)
    return check


def _said(*words):
    return lambda d, r, posts: all(w.lower() in str((r or {}).get("summary", "")).lower() for w in words)


def tasks(url):
    return [
        {"title": "Wikipedia to a file",
         "text": "Look up the height of Mount Everest on Wikipedia and write it into a new file everest.txt in my OpenView-realweb folder.",
         "check": _file("everest.txt", "8")},
        {"title": "Hacker News",
         "text": "Open Hacker News and tell me the titles of the top three stories right now.",
         "check": lambda d, r, posts: bool((r or {}).get("summary"))},
        {"title": "GitHub stars",
         "text": "How many stars does the torvalds/linux repository have on GitHub? Add the number to a new file stars.txt in my OpenView-realweb folder.",
         "check": _file("stars.txt", "k")},
        {"title": "Google Maps",
         "text": "Use Google Maps to find how long it takes to walk from the Eiffel Tower to the Louvre, and tell me.",
         "check": _said("min")},
        {"title": "YouTube",
         "text": "Open YouTube, search for 'lofi hip hop radio' and start playing the first video.",
         "check": lambda d, r, posts: True},
        {"title": "Amazon cart",
         "text": "On amazon.com, find a USB-C to USB-C cable under 10 dollars and add one to the cart. Do not check out.",
         "check": lambda d, r, posts: True},
        {"title": "Minecraft",
         "text": "Open classic.minecraft.net in Chrome and start a game. Then place a row of five blocks on the ground in front of you, and look at the row when it is done.",
         "check": lambda d, r, posts: True},
    ]
