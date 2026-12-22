"""Turn messy file names into a readable title and year.

Uses guessit when it is installed (it knows thousands of release tags). Falls back
to a small regex cleaner. Real titles and covers from TMDB come in phase 4."""

import os
import re

def _guessit():
    """Imported on first use: it takes over a second on a Pi, and the menu comes first."""
    try:
        from guessit import guessit
        return guessit
    except Exception:
        return None

_JUNK = re.compile(
    r"\b(dvd ?rip|dvd|br ?rip|bd ?rip|bluray|web ?rip|web ?dl|hdtv|hdrip|xvid|divx|"
    r"x26[45]|h26[45]|hevc|aac|ac3|mp3|dts|5\.1|720p|1080p|480p|576p|spanish|"
    r"castellano|espa[nñ]ol|esp|spa|dual|latino|vose|subs?|proper|repack|"
    r"limited|unrated|extended|remastered)\b.*$",
    re.IGNORECASE,
)
_YEAR = re.compile(r"(?<!\d)(19[2-9]\d|20[0-4]\d)(?!\d)")
_PART = re.compile(r"\b(?:cd|disco|disc|parte|part|pt)\s*([1-9])\b", re.IGNORECASE)

def _smart_case(title):
    """Fix ALL CAPS or all lowercase names with Spanish sentence case
    ("LO QUE EL VIENTO" -> "Lo que el viento"); leave mixed case alone."""
    if title != title.upper() and title != title.lower():
        return title
    low = title.lower()
    return low[:1].upper() + low[1:]


def _fallback(stem):
    # drop web site prefixes such as "www.site.com - "
    name = re.sub(r"(?i)^\s*\[?(www\.)?[\w-]+\.(com|net|org|es|tv|info)\]?\s*-?\s*", "", stem)
    name = re.sub(r"[._]+", " ", name)
    part = None
    m = _PART.search(name)
    if m:
        part = int(m.group(1))
        name = name[:m.start()] + name[m.end():]
    year = None
    m = _YEAR.search(name)
    if m and m.start() > 0:
        year = m.group(1)
        name = name[:m.start()]
    name = re.sub(r"[\[(].*?[\])]", " ", name)
    name = _JUNK.sub("", name)
    name = re.sub(r"[\[\]()]+|\s-+|-+\s|^-+|-+$", " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name, year, part


def parse(filename):
    """Return dict(title, year, part) for a video file name."""
    stem = os.path.splitext(os.path.basename(filename))[0]
    title, year, part = None, None, None
    guessit = _guessit()
    if guessit is not None:
        try:
            g = guessit(os.path.basename(filename), {"type": "movie"})
            title = g.get("title")
            year = str(g["year"]) if g.get("year") else None
            p = g.get("cd") or g.get("part")
            part = int(p) if isinstance(p, int) else None
        except Exception:
            title = None
    fb_title, fb_year, fb_part = _fallback(stem)
    # guessit sometimes drops words it mistakes for tags ("Ben-Hur" -> "Hur")
    if not title or (title.lower() != fb_title.lower() and title.lower() in fb_title.lower()):
        title = fb_title
    year = year or fb_year
    part = part or fb_part
    if not title:
        title = stem
    return {"title": _smart_case(title.strip()), "year": year, "part": part}
