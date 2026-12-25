"""What every part of the window shares: colours and small helpers."""
import sys
import time

from ytm import art_url

# The palette, 1:1 with Android's Theme.kt (theme.py holds the full set of roles).
# Layered near-black, like Spotify / YT Music: page, surface, cards, pressed.
BG, PANEL, CARD = "#121212", "#181818", "#282828"
CARD_LOW, CARD_HI = "#1f1f1f", "#333333"
# Text: primary white, secondary grey (4.5:1 on every surface), tertiary (3:1).
FG, DIM, FAINT = "#ffffff", "#b3b3b3", "#7a7a7a"
ACCENT = "#ff6a1a"   # Ember orange: primary actions, active state, progress
GOLD = "#ffb020"
# Slider tracks and scrollbar thumbs: light enough to read on dark glass
# (at least 3:1 against any panel colour, WCAG AA for controls).
TRACK, THUMB = "#767676", "#6a6a6a"
LYRIC, LYRIC_PAST = "#d6d6d6", "#b3b3b3"
ISSUES = "https://github.com/Senvor/Ember/issues/new/choose"
APP_ID = "Senvor.Ember"   # Windows AppUserModelID; the installer's shortcuts carry the same one
MOODS = ("Chill", "Lofi", "Sad", "Workout", "Party", "Focus", "Bollywood", "Punjabi")
MAC = sys.platform == "darwin"


def fmt(sec):
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def parse_dur(text):
    """'3:20' or '1:02:03' -> seconds (0 if unknown)."""
    try:
        sec = 0
        for part in str(text or "").split(":"):
            sec = sec * 60 + int(part)
        return sec
    except ValueError:
        return 0


def big_art_urls(t):
    """Cover URLs for the big player, sharpest first: 1200 px album art, or a video's
    maxres / sd / hq thumbnail; the small thumb last."""
    thumb = (t or {}).get("thumb") or ""
    vid = (t or {}).get("id") or ""
    out = []
    if "googleusercontent.com" in thumb or "ggpht.com" in thumb:
        out += [art_url(t, 1200), art_url(t, 544)]
    elif vid and ("ytimg.com" in thumb or not thumb):
        out += [f"https://i.ytimg.com/vi/{vid}/{n}.jpg" for n in ("maxresdefault", "sddefault", "hqdefault")]
    else:
        out.append(art_url(t))
    out.append(thumb)
    return [u for u in dict.fromkeys(out) if u]


def art_key(t):
    """What a song's big cover is kept under: its thumb, or the video's own picture."""
    return (t or {}).get("thumb") or cover_of(t)


def cover_of(t, size=240):
    return art_url(t, size) if t else ""


def greeting():
    h = time.localtime().tm_hour
    return ("Good morning" if 5 <= h < 12 else "Good afternoon" if 12 <= h < 17
            else "Good evening" if 17 <= h < 22 else "Late night")
