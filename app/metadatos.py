"""Real titles and covers from TMDB (themoviedb.org), in Spanish, cached on the SD card.

Without internet, without a key or without a match, the film keeps its cleaned-up
file name and a coloured placeholder cover. The key lives in config.json in the data
folder ({"tmdb_key": "..."}), never in the repository."""

import json
import os
import re
import threading
import time
import unicodedata

from . import ajustes

API = "https://api.themoviedb.org/3"
IMAGES = "https://image.tmdb.org/t/p/w500"
TIMEOUT = 6
MISS_RETRY_DAYS = 7       # a film not found is searched again after this


def normalise(text):
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _similar(a, b):
    """Share of words of a that are in b (0..1)."""
    wa, wb = set(normalise(a).split()), set(normalise(b).split())
    return len(wa & wb) / len(wa) if wa else 0.0


def pick(results, title, year):
    """Best TMDB search result for our cleaned name and year, or None."""
    best, best_score = None, 0.0
    for i, r in enumerate(results[:10]):
        names = [r.get("title") or "", r.get("original_title") or ""]
        sim = max(_similar(title, n) for n in names)
        r_year = (r.get("release_date") or "")[:4]
        score = sim
        if year and r_year:
            diff = abs(int(year) - int(r_year))
            score += 0.5 if diff == 0 else (0.25 if diff == 1 else -0.3)
        score -= i * 0.03                     # TMDB's own order counts a little
        if r.get("poster_path"):
            score += 0.05
        if score > best_score:
            best, best_score = r, score
    return best if best_score >= 0.5 else None


class Http:
    """Tiny wrapper so tests can replace the network."""

    def __init__(self, key):
        import requests
        self.s = requests.Session()
        self.key = key
        if key.startswith("eyJ"):           # v4 "read access token"
            self.s.headers["Authorization"] = f"Bearer {key}"
            self.params = {}
        else:                               # v3 API key
            self.params = {"api_key": key}

    def json(self, path, **params):
        r = self.s.get(API + path, params={**self.params, **params}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()

    def download(self, url, dest):
        r = self.s.get(url, timeout=TIMEOUT * 2)
        r.raise_for_status()
        tmp = dest + ".tmp"
        with open(tmp, "wb") as f:
            f.write(r.content)
        os.replace(tmp, dest)


class Library:
    """Cache of what TMDB said about each name, plus downloaded covers."""

    def __init__(self, http=None, folder=None):
        self.folder = folder or os.path.join(ajustes.data_dir(), "metadatos")
        self.covers = os.path.join(self.folder, "portadas")
        os.makedirs(self.covers, exist_ok=True)
        self.path = os.path.join(self.folder, "cache.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.cache = json.load(f)
        except (OSError, ValueError):
            self.cache = {}
        if http is None:
            key = ajustes.load_config().get("tmdb_key") or os.environ.get("DVDPAPA_TMDB")
            http = Http(key) if key else None
        self.http = http
        self.lock = threading.Lock()

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    @staticmethod
    def key_for(title, year):
        return f"{normalise(title)}|{year or ''}"

    def cached(self, title, year):
        hit = self.cache.get(self.key_for(title, year))
        return hit if hit and not hit.get("miss") else None

    def lookup(self, title, year):
        """Info dict for a film (from cache or TMDB), or None. May hit the network."""
        k = self.key_for(title, year)
        hit = self.cache.get(k)
        if hit and not hit.get("miss"):
            return hit
        if hit and time.time() - hit.get("ts", 0) < MISS_RETRY_DAYS * 86400:
            return None
        if self.http is None:
            return None
        found = self._search(title, year)
        info = self._details(found) if found else None
        with self.lock:
            self.cache[k] = info or {"miss": True, "ts": time.time()}
            self._save()
        return info

    def _search(self, title, year):
        params = {"query": title, "language": "es-ES", "include_adult": "false"}
        res = []
        if year:
            res = self.http.json("/search/movie", year=year, **params).get("results", [])
        if not res:
            res = self.http.json("/search/movie", **params).get("results", [])
        return pick(res, title, year)

    def _details(self, r):
        info = {"tmdb_id": r["id"], "title": r.get("title") or r.get("original_title"),
                "year": (r.get("release_date") or "")[:4] or None,
                "overview": r.get("overview") or "", "poster": None, "runtime": None}
        try:
            d = self.http.json(f"/movie/{r['id']}", language="es-ES")
            info["runtime"] = d.get("runtime") or None
            info["title"] = d.get("title") or info["title"]
        except Exception:
            pass
        if r.get("poster_path"):
            dest = os.path.join(self.covers, f"{r['id']}.jpg")
            try:
                if not os.path.exists(dest):
                    self.http.download(IMAGES + r["poster_path"], dest)
                info["poster"] = os.path.basename(dest)
            except Exception:
                pass
        return info

    def cover_path(self, info):
        return os.path.join(self.covers, info["poster"]) if info and info.get("poster") else None


def fallback_titles(title, min_words=2):
    """The title, then the same with words dropped from the end: names often carry a
    release group or web site the cleaner cannot know ('El Jardín de las Palabras
    ClubAnimeHD'). Never fewer than min_words, so 'Casablanca' alone is not guessed."""
    words = title.split()
    out = [title]
    for n in range(len(words) - 1, min_words - 1, -1):
        out.append(" ".join(words[:n]))
    return out[:4]           # at most 3 extra questions to TMDB per film


class Enricher:
    """Fills in real titles and covers in the background after a scan."""

    def __init__(self, library, movies, on_change):
        self.library = library
        self.movies = list(movies)
        self.on_change = on_change
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        failures = 0
        for m in self.movies:
            try:
                info = None
                for title in fallback_titles(m.title):
                    info = self.library.lookup(title, m.year)
                    if info:
                        break
            except Exception:
                failures += 1
                if failures >= 2:     # no internet (or TMDB down): stop trying for now
                    return
                continue
            if info:
                apply(m, info, self.library)
                self.on_change()


def apply(movie, info, library):
    movie.title = info.get("title") or movie.title
    # keep the year in the file name when TMDB is only one off (US vs Spanish release)
    ty = info.get("year")
    if ty and not (movie.year and abs(int(ty) - int(movie.year)) <= 1):
        movie.year = ty
    movie.poster = library.cover_path(info)
    movie.overview = info.get("overview") or ""
    movie.tmdb_id = info.get("tmdb_id")
    if info.get("runtime") and not movie.duration:
        movie.duration = info["runtime"] * 60
