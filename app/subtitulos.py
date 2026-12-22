"""Spanish subtitles from OpenSubtitles.com (REST API v1).

Search first by the file's hash (exact match with papá's copy), then by title/TMDB id.
The key goes in config.json ({"opensubtitles_key": ..., optional "opensubtitles_user"
and "opensubtitles_password" for a higher daily download limit}) via app.clave."""

import json
import os
import struct
import threading

from . import ajustes

API = "https://api.opensubtitles.com/api/v1"
USER_AGENT = "easydvdpi v0.1"
TIMEOUT = 10
MAX_RESULTS = 4


class NoInternet(Exception):
    pass


class LimitReached(Exception):
    pass


def movie_hash(path):
    """OpenSubtitles hash: size + 64-bit sum of the first and last 64 KiB."""
    block = 65536
    size = os.path.getsize(path)
    if size < block * 2:
        return None
    h = size
    with open(path, "rb") as f:
        for offset in (0, size - block):
            f.seek(offset)
            data = f.read(block)
            for (v,) in struct.iter_unpack("<Q", data):
                h = (h + v) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def language_name(code):
    code = (code or "").lower()
    if code in ("es", "spa", "es-es"):
        return "Español (España)"
    if code in ("ea", "es-mx", "es-419", "es-la"):
        return "Español (Latinoamérica)"
    return "Español"


def rank(results):
    """Best first: exact match with the file, Spain before Latin America, most downloaded."""
    def key(r):
        a = r.get("attributes", {})
        return (not a.get("moviehash_match"), language_name(a.get("language")) != "Español (España)",
                -(a.get("download_count") or 0))
    out, seen = [], set()
    for r in sorted(results, key=key):
        a = r.get("attributes", {})
        files = a.get("files") or []
        if not files or files[0].get("file_id") in seen:
            continue
        seen.add(files[0]["file_id"])
        out.append({"file_id": files[0]["file_id"],
                    "name": language_name(a.get("language")),
                    "note": "Encaja con tu archivo" if a.get("moviehash_match") else "Otra versión",
                    "release": a.get("release") or ""})
    return out[:MAX_RESULTS]


class Client:
    def __init__(self, config=None):
        import requests
        config = config if config is not None else ajustes.load_config()
        self.key = config.get("opensubtitles_key") or os.environ.get("DVDPAPA_OPENSUBTITLES")
        self.user = config.get("opensubtitles_user")
        self.password = config.get("opensubtitles_password")
        self.base = API
        self.token = None
        self.s = requests.Session()
        self.s.headers.update({"Api-Key": self.key or "", "User-Agent": USER_AGENT,
                               "Accept": "application/json"})
        self.requests = requests

    @property
    def available(self):
        return bool(self.key)

    def _call(self, method, path, **kw):
        try:
            r = self.s.request(method, self.base + path, timeout=TIMEOUT, **kw)
        except self.requests.RequestException as e:
            raise NoInternet() from e
        if r.status_code in (406, 429) and path == "/download":
            raise LimitReached()
        r.raise_for_status()
        return r.json()

    def _login(self):
        if self.token or not (self.user and self.password):
            return
        try:
            d = self._call("POST", "/login", json={"username": self.user, "password": self.password})
        except NoInternet:
            raise
        except Exception:
            return   # wrong password: keep going anonymously
        self.token = d.get("token")
        if d.get("base_url"):
            self.base = f"https://{d['base_url']}/api/v1"
        if self.token:
            self.s.headers["Authorization"] = f"Bearer {self.token}"

    def search(self, movie):
        """List of up to MAX_RESULTS choices for the film, best first."""
        found = []
        h = None
        try:
            h = movie_hash(movie.parts[0])
        except OSError:
            pass
        # parameters sorted and lowercase, as the API asks (it redirects otherwise)
        if h:
            found += self._call("GET", "/subtitles", params={"languages": "es", "moviehash": h}).get("data", [])
        if getattr(movie, "tmdb_id", None):
            found += self._call("GET", "/subtitles", params={
                "languages": "es", "tmdb_id": movie.tmdb_id}).get("data", [])
        elif not found:
            params = {"languages": "es", "query": movie.title.lower()}
            if movie.year:
                params["year"] = movie.year
            found += self._call("GET", "/subtitles", params=dict(sorted(params.items()))).get("data", [])
        return rank(found)

    def download(self, choice, folder):
        """Download a chosen subtitle as .srt; returns its local path."""
        self._login()
        d = self._call("POST", "/download", json={"file_id": choice["file_id"], "sub_format": "srt"})
        if not d.get("link"):
            raise LimitReached()
        try:
            r = self.s.get(d["link"], timeout=TIMEOUT * 2)
            r.raise_for_status()
        except self.requests.RequestException as e:
            raise NoInternet() from e
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{choice['file_id']}.srt")
        with open(path, "wb") as f:
            f.write(r.content)
        return path


class Memory:
    """Remembers which downloaded subtitle goes with which film (by file path and size)."""

    def __init__(self):
        self.folder = os.path.join(ajustes.data_dir(), "subtitulos")
        os.makedirs(self.folder, exist_ok=True)
        self.path = os.path.join(self.folder, "elegidos.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    @staticmethod
    def key(movie):
        try:
            size = os.path.getsize(movie.parts[0])
        except OSError:
            size = 0
        return f"{movie.filename}|{size}"

    def get(self, movie):
        p = self.data.get(self.key(movie))
        return p if p and os.path.exists(p) else None

    def set(self, movie, path):
        self.data[self.key(movie)] = path
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)


class Job:
    """Runs a search or a download in the background; the screen polls .done."""

    def __init__(self, fn, *args):
        self.done = False
        self.result = None
        self.error = None
        threading.Thread(target=self._run, args=(fn, args), daemon=True).start()

    def _run(self, fn, args):
        try:
            self.result = fn(*args)
        except Exception as e:
            self.error = e
        self.done = True


def error_text(e):
    if isinstance(e, LimitReached):
        return "Hoy ya no se pueden bajar más subtítulos. Prueba mañana."
    if isinstance(e, NoInternet):
        return "No hay conexión a internet ahora mismo."
    return "No he podido buscar los subtítulos."
