"""Find the DVD reader / USB stick and the films on it.

A watcher is polled about once a second and reports one of these states:
  ("none", None)           nothing plugged in
  ("nodisc", None)         the DVD reader is there but has no disc
  ("detecting", kind)      a device appeared and is being mounted
  ("ready", Source)        mounted and readable
"""

import os
import string
import subprocess
import sys
import threading
import zlib

from . import nombres

VIDEO_EXT = {".avi", ".mp4", ".mkv", ".m4v", ".mpg", ".mpeg", ".mov", ".wmv",
             ".divx", ".ogm", ".webm", ".flv", ".ts", ".m2ts"}
SUB_EXT = {".srt", ".ass", ".ssa", ".sub", ".vtt"}
MAX_DEPTH = 4
MIN_SAMPLE_SIZE = 80 * 1024 * 1024  # files called "sample" below this are skipped

# Where the Pi's udev rule mounts things (see system/99-dvdpapa-montaje.rules)
LINUX_MEDIA_ROOTS = ("/media/dvdpapa/", "/media/", "/run/media/")


class Source:
    def __init__(self, kind, path, label=""):
        self.kind = kind            # "usb", "disco" or "carpeta"
        self.path = path
        self.label = label
        self.id = f"{kind}:{path}"

    @property
    def name(self):
        """How the source is called on screen."""
        return "Disco" if self.kind == "disco" else "Memoria USB"

    @property
    def reading_text(self):
        return "Leyendo el disco…" if self.kind == "disco" else "Leyendo la memoria USB…"


class Movie:
    def __init__(self, path):
        self.path = path
        self.filename = os.path.basename(path)
        info = nombres.parse(self.filename)
        self.title = info["title"]
        self.year = info["year"]
        self.part = info["part"]
        self.parts = [path]          # several files when the film is split (cd1, cd2…)
        self.subtitle_files = []
        self.colour_index = zlib.crc32(self.title.lower().encode("utf-8")) % 6
        # Filled lazily by probe() where ffprobe exists
        self.duration = None
        self.sub_tracks = None
        self.probed = False
        # Filled from TMDB (metadatos.py) when there is internet and a key
        self.poster = None
        self.overview = ""
        self.tmdb_id = None
        self.chosen_sub = None       # subtitle file papá picked (downloaded), if any

    @property
    def duration_text(self):
        if not self.duration:
            return None
        mins = int(self.duration // 60)
        if mins == 0:
            return f"{int(self.duration)} s"
        h, m = divmod(mins, 60)
        if h:
            return f"{h} h {m} min" if m else f"{h} h"
        return f"{m} min"


def _is_sample(path, name):
    if "sample" not in name.lower():
        return False
    try:
        return os.path.getsize(path) < MIN_SAMPLE_SIZE
    except OSError:
        return True


def scan(root):
    """Walk a mounted device and return the films found, sorted by title."""
    videos, subs = [], []
    root_depth = root.rstrip("\\/").count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
        # skip hidden and system folders, and do not go too deep
        dirnames[:] = [d for d in dirnames if not d.startswith((".", "$"))
                       and d.lower() not in ("system volume information", "recycler")]
        if dirpath.count(os.sep) - root_depth >= MAX_DEPTH:
            dirnames[:] = []
        for fn in filenames:
            if fn.startswith("."):
                continue
            ext = os.path.splitext(fn)[1].lower()
            full = os.path.join(dirpath, fn)
            if ext in VIDEO_EXT and not _is_sample(full, fn):
                videos.append(full)
            elif ext in SUB_EXT:
                subs.append(full)

    movies = [Movie(p) for p in sorted(videos)]

    # Join split films (cd1, cd2…) that share title and folder
    joined, by_key = [], {}
    for m in movies:
        key = (os.path.dirname(m.path), m.title.lower(), m.year)
        if m.part and key in by_key:
            by_key[key].parts.append(m.path)
            continue
        if m.part:
            by_key[key] = m
        joined.append(m)

    # Subtitle files next to the video with the same base name (or the only video there)
    for m in joined:
        stem = os.path.splitext(m.path)[0].lower()
        folder = os.path.dirname(m.path)
        for s in subs:
            if os.path.splitext(s)[0].lower().startswith(stem) or (
                    os.path.dirname(s) == folder
                    and sum(1 for x in joined if os.path.dirname(x.path) == folder) == 1):
                m.subtitle_files.append(s)

    joined.sort(key=lambda m: (m.title.lower(), m.year or ""))
    return joined


def probe(movie):
    """Ask ffprobe for duration and subtitle tracks. Quietly does nothing without it."""
    if movie.probed:
        return
    movie.probed = True
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration:stream=codec_type",
             "-of", "default=nw=1", movie.parts[0]],
            capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return
    total, subs = 0.0, 0
    for line in out.splitlines():
        if line.startswith("duration="):
            try:
                total = float(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line == "codec_type=subtitle":
            subs += 1
    if total:
        movie.duration = total
    movie.sub_tracks = subs


class Scanner:
    """Runs scan() in the background so the screen keeps moving."""

    def __init__(self, source, library=None, sub_memory=None):
        self.source = source
        self.library = library
        self.sub_memory = sub_memory
        self.result = None
        self.done = False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            self.result = scan(self.source.path)
            if self.sub_memory:
                for m in self.result:
                    path = self.sub_memory.get(m)
                    if path:
                        m.chosen_sub = path
                        m.subtitle_files.append(path)
            if self.library:
                # titles and covers already known: show them from the first frame
                from . import metadatos
                for m in self.result:
                    info = self.library.cached(m.title, m.year)
                    if info:
                        metadatos.apply(m, info, self.library)
        except Exception:
            self.result = []
        self.done = True


# --- watchers ------------------------------------------------------------------

class LinuxWatcher:
    """Pi: USB sticks are /dev/sd*, the DVD reader /dev/sr*. A udev rule mounts them."""

    def poll(self):
        mounts = []
        try:
            with open("/proc/mounts", encoding="utf-8") as f:
                for line in f:
                    dev, mp = line.split()[:2]
                    mp = mp.replace("\\040", " ")
                    if dev.startswith("/dev/") and mp.startswith(LINUX_MEDIA_ROOTS):
                        mounts.append((dev, mp))
        except OSError:
            pass
        if mounts:
            # the most recent mount is listed last
            dev, mp = mounts[-1]
            kind = "disco" if "/sr" in dev else "usb"
            return ("ready", Source(kind, mp, os.path.basename(mp)))

        has_reader = has_disc = has_usb = False
        try:
            blocks = os.listdir("/sys/block")
        except OSError:
            blocks = []
        for b in blocks:
            if b.startswith("sr"):
                has_reader = True
                if _read_int(f"/sys/block/{b}/size") > 0:
                    has_disc = True
            elif b.startswith("sd"):
                has_usb = True
        if has_usb:
            return ("detecting", "usb")
        if has_disc:
            return ("detecting", "disco")
        if has_reader:
            return ("nodisc", None)
        return ("none", None)


def _read_int(path):
    try:
        with open(path) as f:
            return int(f.read().strip() or 0)
    except (OSError, ValueError):
        return 0


class WindowsWatcher:
    """PC tests: removable drives and optical drives as Windows reports them."""

    def __init__(self):
        import ctypes
        self.k32 = ctypes.windll.kernel32
        self.k32.SetErrorMode(1)  # no "insert a disk" pop-ups

    def poll(self):
        best = ("none", None)
        mask = self.k32.GetLogicalDrives()
        for i, letter in enumerate(string.ascii_uppercase):
            if not mask & (1 << i) or letter in "AB":
                continue
            root = f"{letter}:\\"
            dtype = self.k32.GetDriveTypeW(root)
            if dtype not in (2, 5):  # 2 = removable, 5 = CD/DVD
                continue
            if os.path.exists(root):
                return ("ready", Source("disco" if dtype == 5 else "usb", root, letter))
            if dtype == 5:
                best = ("nodisc", None)
        return best


class FolderWatcher:
    """Simulates plugging a stick that holds a given folder (F2 plugs, F3 unplugs)."""

    def __init__(self, folder, kind="usb"):
        self.folder = folder
        self.kind = kind
        self.plugged = False

    def plug(self, on):
        self.plugged = on

    def poll(self):
        if self.plugged:
            return ("ready", Source(self.kind, self.folder, os.path.basename(self.folder)))
        return ("none", None)


def make_watcher(folder=None):
    if folder:
        return FolderWatcher(folder)
    if sys.platform == "win32":
        return WindowsWatcher()
    return LinuxWatcher()
