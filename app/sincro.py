"""Fit subtitles to the film by listening to it, entirely on the device.

app/escucha.py does the work with a small voice detector (no speech recognition, no
internet): it hears a quarter of the film, in pieces, and slides / stretches the subtitle
so its lines match. It fixes a fixed delay and the 25 vs 23.976 fps drift of old rips.

It runs in its own small venv (scripts/instalar.sh) so it never clashes with the system
Python; if that is missing, the app simply offers the manual buttons."""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

from . import ajustes

TIMEOUT_S = 1200         # a long film heard whole on a Pi 3 with something else running
TEXT_CODECS = ("subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text")


def tool():
    """Python of the venv that has numpy and webrtcvad, or None."""
    venv = os.path.join(ajustes.data_dir(), "sync-venv")
    for p in (os.path.join(venv, "bin", "python"), os.path.join(venv, "Scripts", "python.exe")):
        if os.path.exists(p):
            return p
    return None


def available():
    return tool() is not None


def out_path(sub_path):
    folder = os.path.join(ajustes.data_dir(), "subtitulos")
    os.makedirs(folder, exist_ok=True)
    base = os.path.splitext(os.path.basename(sub_path))[0]
    base = re.sub(r"\.sincro$", "", base)
    return os.path.join(folder, f"{base}.sincro.srt")


class Progress:
    """How far it has got; fed by the worker, read by the screen. It listens to a quarter
    of the film, and to another one each time the match is not clear."""

    def __init__(self):
        self.round = 1
        self.done = 0.0              # 0..1 of this round
        self.round_at = time.monotonic()
        self.cancelled = False
        self._proc = None
        self._lock = threading.Lock()

    def cancel(self):
        """Stop the work at once, from the screen."""
        with self._lock:
            self.cancelled = True
            if self._proc:
                _kill(self._proc)

    def working(self, proc):
        """The program that is doing the work now (None: none)."""
        with self._lock:
            self._proc = proc
            if proc and self.cancelled:
                _kill(proc)

    def feed(self, line):
        """A line of escucha.py: 'P <percent> <round>'."""
        found = re.match(r"P (\d+) (\d+)", line)
        if found:
            percent, number = int(found[1]) / 100, int(found[2])
            if number != self.round:
                self.round, self.round_at = number, time.monotonic()
            self.done = percent

    @property
    def percent(self):
        return min(99, int((self.round - 1 + self.done) / self.round * 100))

    @property
    def text(self):
        if self.round > 1:
            return "No lo tengo claro, escucho un poco más"
        if self.done < 0.1:
            return "Empezando a escuchar la película"
        if self.done >= 1:
            return "Casi listo"
        left = (time.monotonic() - self.round_at) * (1 - self.done) / self.done
        if left < 45:
            return "Falta menos de un minuto"
        minutes = round(left / 60)
        return "Falta 1 minuto, más o menos" if minutes <= 1 else f"Faltan {minutes} minutos, más o menos"


def _kill(proc):
    """The program and the ffmpegs it has started: left alone, those would go on reading
    the disc for minutes."""
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, signal.SIGKILL)      # its own group: start_new_session
        else:
            proc.kill()
    except OSError:
        pass            # it had just finished


def on_disc(path):
    """Is it on a CD/DVD? (mounted by system/99-dvdpapa-montaje.rules)"""
    return re.match(r"/media/dvdpapa/sr\d+/", os.path.realpath(path)) is not None


def _run_tool(cmd, progress):
    """Run escucha.py or ffmpeg, following its progress. Returns (exit code, output)."""
    if progress and progress.cancelled:
        raise RuntimeError("cancelled")
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", start_new_session=True)
    timer = threading.Timer(TIMEOUT_S, _kill, [proc])
    timer.start()
    if progress:
        progress.working(proc)
    lines = []
    try:
        for line in proc.stdout:
            lines.append(line)
            if progress:
                progress.feed(line)
        return proc.wait(), "".join(lines)
    finally:
        timer.cancel()
        if progress:
            progress.working(None)


def sync(video, sub_path, out=None, progress=None):
    """Write a fitted copy of sub_path next to the app's data. Returns
    {'path', 'offset', 'scale'}; raises RuntimeError if it cannot be done."""
    exe = tool()
    if not exe:
        raise RuntimeError("el ajuste automático no está instalado")
    out = out or out_path(sub_path)
    source = sub_path
    if not sub_path.lower().endswith(".srt"):
        source = out + ".original.srt"
        extract_embedded(sub_path, "s:0", source, progress)       # .ass, .vtt… read as .srt
    cmd = [exe, os.path.join(os.path.dirname(os.path.abspath(__file__)), "escucha.py"),
           video, source, out]
    if on_disc(video):
        cmd.append("1")      # one piece at a time: a disc is very slow jumping between three
    if sys.platform.startswith("linux") and shutil.which("nice"):
        cmd = ["nice", "-n", "10"] + cmd      # never fight the menus for the CPU
    try:
        code, log = _run_tool(cmd, progress)
    finally:
        if source != sub_path and os.path.exists(source):
            os.remove(source)
    result = re.search(r"^R (\S+) (\S+)", log, re.M)
    if code != 0 or not result:
        raise RuntimeError("no se ha podido sincronizar")
    return {"path": out, "offset": float(result[1]), "scale": float(result[2])}


def extract_embedded(video, ff_index, out, progress=None):
    """Copy a text subtitle track out of the film (mkv/mp4) into an .srt file. It has to
    read the whole film: minutes from a disc."""
    code, _ = _run_tool(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", video,
                         "-map", f"0:{ff_index}", out], progress)
    if code != 0 or not os.path.exists(out):
        raise RuntimeError("no se ha podido sacar la pista de subtítulos")
    return out


def sync_track(video, track, progress=None):
    """Fit the subtitle mpv is showing now (its 'current-tracks/sub' dict)."""
    if track.get("external"):
        return sync(video, track["external-filename"], progress=progress)
    codec = (track.get("codec") or "").lower()
    if codec not in TEXT_CODECS or track.get("ff-index") is None:
        raise ValueError("picture subtitles")      # DVD/Blu-ray image subtitles: manual only
    folder = os.path.join(ajustes.data_dir(), "subtitulos")
    os.makedirs(folder, exist_ok=True)
    base = re.sub(r"[^\w.-]+", "_", os.path.splitext(os.path.basename(video))[0])[:60]
    raw = os.path.join(folder, f"{base}.pista{track['ff-index']}.srt")
    extract_embedded(video, track["ff-index"], raw, progress)
    return sync(video, raw, progress=progress)


class Delays:
    """Manual 'Antes / Después' nudges, remembered per film (seconds)."""

    def __init__(self, folder=None):
        self.path = os.path.join(folder or ajustes.data_dir(), "retrasos.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def get(self, key):
        return float(self.data.get(key, 0.0))

    def set(self, key, value):
        value = round(value, 2)
        if value:
            self.data[key] = value
        else:
            self.data.pop(key, None)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)
