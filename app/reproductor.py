"""Plays films with mpv and controls it through its JSON IPC socket.

Polled from the main loop (no threads): on Windows a named pipe opened as a plain
file blocks writes while another thread is reading, so we peek instead."""

import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

from . import estilo as E
from .osd import RES_X, RES_Y, fs_per_em

_SPANISH_LANGS = {"spa", "es", "esp", "es-es", "es-419", "es-mx", "spanish", "cas", "castellano"}
_SPANISH_WORDS = ("español", "espanol", "castellano", "spanish", "latino")
_FORCED_WORDS = ("forzad", "forced", "cartel", "signs", "letreros")


def _is_spanish(t):
    lang = (t.get("lang") or "").lower()
    title = (t.get("title") or "").lower()
    return lang in _SPANISH_LANGS or any(w in title for w in _SPANISH_WORDS)


def _is_forced(t):
    title = (t.get("title") or "").lower()
    return bool(t.get("forced")) or any(w in title for w in _FORCED_WORDS)


def _rank(t):
    """Lower is better: Spain before Latin America, files next to the film first."""
    title = (t.get("title") or "").lower() + (t.get("lang") or "").lower()
    return (("latino" in title or "419" in title), not t.get("external"), t.get("id", 0))


_LANG_NAMES = {"spa": "Español", "es": "Español", "jpn": "Japonés", "ja": "Japonés",
               "eng": "Inglés", "en": "Inglés", "fre": "Francés", "fra": "Francés", "fr": "Francés",
               "ita": "Italiano", "it": "Italiano", "ger": "Alemán", "deu": "Alemán", "de": "Alemán",
               "por": "Portugués", "pt": "Portugués", "cat": "Catalán", "ca": "Catalán"}
# titles written without accents, as they often come in films
_ACCENTS = {"japones": "Japonés", "ingles": "Inglés", "frances": "Francés", "aleman": "Alemán",
            "portugues": "Portugués", "catalan": "Catalán", "espanol": "Español"}


# titles that say nothing about the language ("Track 1", "AC3 5.1", "Stereo"...)
_GENERIC = re.compile(r"^\W*((pista|track|audio|sonido|stream)\W*\d*|(ac-?3|e-?ac-?3|dts(-hd)?|aac|mp3|"
                      r"flac|opus|truehd|pcm|dolby( digital)?|stereo|est[eé]reo|mono|surround|"
                      r"\d\.\d|\d+ ?ch|\d+ ?kbps)[\W\d]*)+$", re.I)


def audio_name(t, n):
    """What papá reads for an audio track: its title, its language, or 'Pista n'."""
    title = (t.get("title") or "").strip()
    if title and not _GENERIC.match(title):
        return _ACCENTS.get(title.lower(), title[:1].upper() + title[1:])
    return _LANG_NAMES.get((t.get("lang") or "").lower(), f"Pista {n}")


def subs_for_audio(tracks, audio_id):
    """Subtitles that go with the audio papá picked: as choose_tracks, with only that
    audio. Japanese audio gets Spanish subtitles; Spanish audio, none (or forced ones)."""
    only = [t for t in tracks if t.get("type") != "audio" or t.get("id") == audio_id]
    _, sid, has_es = choose_tracks(only)
    return sid, has_es


def choose_tracks(tracks):
    """Pick audio and subtitles for papá. Returns (audio_id or None to keep mpv's,
    sub_id or "no", has_spanish_subs).
    - Spanish audio: Spanish audio, and subtitles only for forced/sign tracks.
    - Other or unknown audio: full Spanish subtitles (not the sign-only ones);
      failing that, an external subtitle file with no language set."""
    audio = [t for t in tracks if t.get("type") == "audio"]
    subs = [t for t in tracks if t.get("type") == "sub"]
    es_audio = sorted((t for t in audio if _is_spanish(t)), key=_rank)
    es_subs = [t for t in subs if _is_spanish(t)]
    full = sorted((t for t in es_subs if not _is_forced(t)), key=_rank)
    forced = sorted((t for t in es_subs if _is_forced(t)), key=_rank)
    has_es = bool(full)
    if es_audio:
        return es_audio[0]["id"], (forced[0]["id"] if forced else "no"), has_es
    if full:
        return None, full[0]["id"], True
    unknown_ext = [t for t in subs if t.get("external") and not t.get("lang")]
    if unknown_ext:
        return None, unknown_ext[0]["id"], True
    return None, "no", False


def _connected_hdmi_card():
    """Pi: ALSA card of the HDMI port that has the TV plugged in. With a single HDMI
    port (Pi 3) the card is 'vc4hdmi'; with two (Pi 4), 'vc4hdmi0' and 'vc4hdmi1'."""
    try:
        with open("/proc/asound/cards") as f:
            if "[vc4hdmi " in f.read():
                return "vc4hdmi"
    except OSError:
        pass
    for path in sorted(glob.glob("/sys/class/drm/card*-HDMI-A-*/status")):
        try:
            with open(path) as f:
                if f.read().strip() == "connected":
                    return "vc4hdmi1" if "HDMI-A-2" in path else "vc4hdmi0"
        except OSError:
            pass
    return "vc4hdmi0"


def tv_sound_device():
    return f"plughw:CARD={_connected_hdmi_card()},DEV=0"


def default_platform_args(drm):
    if not drm:
        return []
    # Phase-0 tests (Pi 3): software decoding is the mode that showed a real picture;
    # --hwdec=v4l2m2m gave a black screen. To be re-checked on the Pi 4's TV.
    # 1080p even on a 4K TV: at 4K the Pi 4 cannot draw every frame in time (films jump)
    # and DVD-quality films gain nothing. mpv ignores the boot's video= setting.
    return ["--vo=gpu", "--gpu-context=drm", "--drm-mode=1920x1080@60", "--hwdec=no",
            # lighter scaling: the Pi 4 drew a 1080p film too late (DVD quality loses nothing)
            "--profile=fast",
            f"--audio-device=alsa/{tv_sound_device()}"]


class _Pipe:
    """Non-blocking line reader/writer over a unix socket or a Windows named pipe."""

    def __init__(self, path):
        self.buf = b""
        if sys.platform == "win32":
            import ctypes
            import msvcrt
            self.f = open(path, "r+b", buffering=0)
            self._handle = msvcrt.get_osfhandle(self.f.fileno())
            self._ctypes = ctypes
            self.sock = None
        else:
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.connect(path)
            self.sock.setblocking(False)
            self.f = None

    def send(self, obj):
        data = (json.dumps(obj) + "\n").encode("utf-8")
        if self.sock:
            self.sock.setblocking(True)
            try:
                self.sock.sendall(data)
            finally:
                self.sock.setblocking(False)
        else:
            self.f.write(data)

    def read_lines(self):
        chunk = b""
        if self.sock:
            while True:
                try:
                    part = self.sock.recv(65536)
                except (BlockingIOError, InterruptedError):
                    break
                if not part:
                    raise ConnectionError("mpv closed the socket")
                chunk += part
        else:
            ct = self._ctypes
            avail = ct.c_ulong(0)
            ok = ct.windll.kernel32.PeekNamedPipe(ct.c_void_p(self._handle), None, 0, None,
                                                  ct.byref(avail), None)
            if not ok:
                raise ConnectionError("mpv closed the pipe")
            if avail.value:
                chunk = self.f.read(avail.value)
        self.buf += chunk
        *lines, self.buf = self.buf.split(b"\n")
        return [json.loads(l) for l in lines if l.strip()]

    def close(self):
        try:
            (self.sock or self.f).close()
        except OSError:
            pass


class Player:
    def __init__(self, settings, config, drm=False):
        self.settings = settings
        self.drm = drm
        self.exe = config.get("mpv") or shutil.which("mpv")
        self.config = config
        self.proc = None
        self.pipe = None
        self.paused = False
        self.position = 0.0
        self.duration = 0.0
        self._started = 0.0
        self._req = 0
        self._callbacks = {}
        self.has_spanish_subs = None   # known once the film has loaded
        self.audio_tracks = []         # [(id, name)] when the film has more than one
        self.audio_id = None
        self._chosen_sub = None

    @property
    def available(self):
        return bool(self.exe)

    @property
    def running(self):
        return self.proc is not None

    def _ipc_path(self):
        if sys.platform == "win32":
            return rf"\\.\pipe\dvdpapa-mpv-{os.getpid()}"
        return f"/tmp/dvdpapa-mpv-{os.getpid()}.sock"

    def sub_style_args(self):
        return self.style_args(self.settings["sub_size"], self.settings["sub_background"])

    @staticmethod
    def style_args(size_index, background):
        # same visual size as the pygame preview (mpv measures fonts like libass)
        size = round(E.SUB_SIZES[size_index][1] * fs_per_em(True))
        args = ["--sub-font=Atkinson Hyperlegible", "--sub-bold=yes",
                f"--sub-font-size={size}", "--sub-ass-override=force",
                "--sub-border-size=3", "--sub-shadow-offset=1"]
        if background:
            args += ["--sub-border-style=background-box", "--sub-back-color=#C7000000"]
        else:
            args += ["--sub-border-style=outline-and-shadow"]
        return args

    def start(self, movie, wid=None, start_at=0, part=0, sub_delay=0.0):
        """Launch mpv for a film. Returns False if mpv is missing or fails to start."""
        if not self.available:
            return False
        self.stop()
        ipc = self._ipc_path()
        if sys.platform != "win32" and os.path.exists(ipc):
            os.unlink(ipc)
        args = [self.exe, "--no-config", f"--input-ipc-server={ipc}",
                "--force-window=yes", "--keep-open=no", "--idle=no",
                "--no-input-default-bindings", "--input-vo-keyboard=no", "--no-osc",
                "--really-quiet", "--fullscreen" if wid is None else f"--wid={wid}",
                f"--osd-fonts-dir={E.FONTS_DIR}", f"--sub-fonts-dir={E.FONTS_DIR}",
                "--osd-font=Atkinson Hyperlegible", "--osd-font-size=48", "--osd-bold=yes",
                "--slang=spa,es,esp,es-ES,spanish", "--alang=spa,es,esp,es-ES,spanish",
                "--sub-auto=fuzzy"]
        args += self.sub_style_args()
        args += [f"--sub-file={s}" for s in movie.subtitle_files]
        if part:
            args.append(f"--playlist-start={int(part)}")
        if start_at:
            args.append(f"--start={int(start_at)}")
        if sub_delay:
            args.append(f"--sub-delay={sub_delay:.2f}")
        # asked for every film: the TV may be on the other HDMI port by now
        args += self.config.get("mpv_args") or default_platform_args(self.drm)
        args += ["--"] + movie.parts
        try:
            self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.proc = None
            return False
        self._ipc = ipc
        self._started = time.monotonic()
        self.paused = False
        self.position = 0.0
        self.duration = 0.0
        self.part = int(part)
        self.has_spanish_subs = None
        self.audio_tracks, self.audio_id = [], None
        self._chosen_sub = movie.chosen_sub
        self._callbacks.clear()
        return True

    def _connect(self):
        try:
            self.pipe = _Pipe(self._ipc)
        except OSError:
            return
        self._send("observe_property", 1, "pause")
        self._send("observe_property", 2, "time-pos")
        self._send("observe_property", 3, "duration")
        self._send("observe_property", 4, "playlist-pos")

    def _send(self, *cmd, callback=None):
        return self._send_raw(list(cmd), callback)

    def _send_raw(self, command, callback=None):
        if not self.pipe:
            return
        self._req += 1
        if callback:
            self._callbacks[self._req] = callback
        try:
            self.pipe.send({"command": command, "request_id": self._req})
        except OSError:
            pass

    def _downloaded_sub(self, tracks):
        """Subtitles papá downloaded for this film win over everything else."""
        for t in tracks:
            if self._chosen_sub and t.get("type") == "sub" and \
                    os.path.normpath(t.get("external-filename") or "") == os.path.normpath(self._chosen_sub):
                return t["id"]
        return None

    def _on_tracks(self, tracks):
        tracks = tracks or []
        aid, sid, has_es = choose_tracks(tracks)
        audio = [t for t in tracks if t.get("type") == "audio"]
        if aid is None and audio:
            aid = next((t["id"] for t in audio if t.get("selected")), audio[0]["id"])
        self.audio_id = aid
        self.audio_tracks = [(t["id"], audio_name(t, i + 1)) for i, t in enumerate(audio)] \
            if len(audio) > 1 else []
        mine = self._downloaded_sub(tracks)
        if mine is not None:
            sid, has_es = mine, True
        if aid is not None:
            self._send("set_property", "aid", aid)
        self._send("set_property", "sid", sid)
        self.has_spanish_subs = has_es

    def audio_name(self):
        return dict(self.audio_tracks).get(self.audio_id, "")

    def next_audio(self):
        """Next audio track, with the subtitles that go with it. Returns its name."""
        ids = [i for i, _ in self.audio_tracks]
        if not ids:
            return ""
        self.audio_id = ids[(ids.index(self.audio_id) + 1) % len(ids)] if self.audio_id in ids else ids[0]
        self._send("set_property", "aid", self.audio_id)

        def got(tracks):
            sid, has_es = subs_for_audio(tracks or [], self.audio_id)
            mine = self._downloaded_sub(tracks or [])
            if mine is not None and sid != "no":
                sid = mine
            self._send("set_property", "sid", sid)
            self.has_spanish_subs = has_es or mine is not None
        self._send("get_property", "track-list", callback=got)
        return self.audio_name()

    def poll(self):
        """Call every frame. Returns 'ended' once mpv has exited, else None."""
        if not self.proc:
            return None
        if self.proc.poll() is not None:
            self._cleanup()
            return "ended"
        if not self.pipe and time.monotonic() - self._started < 15:
            self._connect()
        if self.pipe:
            try:
                for msg in self.pipe.read_lines():
                    rid = msg.get("request_id")
                    if rid in self._callbacks and "error" in msg:
                        cb = self._callbacks.pop(rid)
                        if msg["error"] == "success":
                            cb(msg.get("data"))
                    elif msg.get("event") == "file-loaded":
                        self._send("get_property", "track-list", callback=self._on_tracks)
                    elif msg.get("event") == "property-change":
                        name, val = msg.get("name"), msg.get("data")
                        if name == "pause":
                            self.paused = bool(val)
                        elif name == "time-pos" and val is not None:
                            self.position = float(val)
                        elif name == "duration" and val is not None:
                            self.duration = float(val)
                        elif name == "playlist-pos" and val is not None and val >= 0:
                            if int(val) != self.part:
                                self.part, self.position = int(val), 0.0
            except (ConnectionError, OSError, ValueError):
                pass
        return None

    # --- commands -------------------------------------------------------------
    def toggle_pause(self):
        self._send("cycle", "pause")

    def set_pause(self, on):
        self._send("set_property", "pause", bool(on))
        self.paused = bool(on)

    def seek_to(self, seconds):
        self._send("seek", round(seconds, 1), "absolute+keyframes")
        self.position = float(seconds)

    def show_text(self, text, ms=2000):
        self._send("show-text", text, ms)

    def overlay(self, ass):
        """Draw (or with None, remove) the in-film menu on top of the video."""
        cmd = {"name": "osd-overlay", "id": 1, "format": "ass-events" if ass else "none",
               "data": ass or "", "res_x": RES_X, "res_y": RES_Y, "z": 10}
        self._send_raw(cmd)

    def add_subtitle(self, path):
        """Load a just-downloaded subtitle file and show it now."""
        self._chosen_sub = path
        self.has_spanish_subs = True
        self._send("sub-add", path, "select")

    def get_property(self, name, callback):
        self._send("get_property", name, callback=callback)

    def set_property(self, name, value):
        self._send("set_property", name, value)

    def apply_sub_style(self, size_index=None, background=None):
        if size_index is None:
            size_index, background = self.settings["sub_size"], self.settings["sub_background"]
        for a in self.style_args(size_index, background):
            name, val = a[2:].split("=", 1)
            self._send("set_property", name, val)

    def stop(self):
        if not self.proc:
            return
        self._send("quit")
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self._cleanup()

    def _cleanup(self):
        if self.pipe:
            self.pipe.close()
        self.pipe = None
        self.proc = None
