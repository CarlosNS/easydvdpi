"""New versions of the player: finds them, installs them and decides when.

A version is published by raising the number in the VERSION file of the repository's
default branch (it is public, so no key is needed). It is downloaded next to the one in
use and has to pass a test (python -m app --comprobar) before lanzador.py is told to use
it; the change happens at the next start, or in a quiet moment of the menus. If the new
one does not hold, lanzador.py goes back by itself.

Only the player itself is updated: changes in system/ or new packages need
scripts/instalar.sh by hand."""

import compileall
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta

import lanzador

from . import ajustes
from .subtitulos import Job

REPO = "CarlosNS/easydvdpi"
VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/HEAD/VERSION"
CODE_URL = f"https://codeload.github.com/{REPO}/tar.gz/HEAD"
MAX_BYTES = 50_000_000
TIMEOUT = 20
FIRST_CHECK_S = 20           # after starting: the menus first
CHECK_EVERY_S = 6 * 3600
RETRY_S = 15 * 60            # no answer (internet down...)
CONFIRM_S = 20               # running this long means the version works
QUIET_S = 120                # without keys, before changing version from the menus
CLOCK_WAIT_S = 120
CLOCK_FILE = "/run/systemd/timesync/synchronized"

DAYS = ["Todos los días", "Los lunes", "Los martes", "Los miércoles", "Los jueves",
        "Los viernes", "Los sábados", "Los domingos"]


def last_slot(now, day, hour):
    """The last time the chosen day (index in DAYS) and hour came, as a datetime."""
    slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    while slot > now or (day and slot.weekday() != day - 1):
        slot -= timedelta(days=1)
    return slot


def newer(a, b):
    return (lanzador.parse(a) or (0,)) > (lanzador.parse(b) or (0,))


def _open(url):
    return urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "easydvdpi"}), timeout=TIMEOUT)


def fetch_latest():
    """Number of the version published in the repository."""
    with _open(VERSION_URL) as r:
        text = r.read(100).decode("utf-8", "replace").strip()
    if not lanzador.parse(text):
        raise ValueError("odd VERSION file")
    return text


def self_test(folder):
    """Start that copy without a screen and with empty data: it has to draw a menu."""
    with tempfile.TemporaryDirectory(prefix="dvdpapa-prueba-") as data:
        env = {k: v for k, v in os.environ.items() if k != "DVDPAPA_LANZADOR"}
        env.update(DVDPAPA_DATOS=data, SDL_VIDEODRIVER="dummy")
        cmd = [sys.executable, "-m", "app", "--comprobar"]
        if shutil.which("nice"):
            cmd = ["nice", "-n", "10"] + cmd
        r = subprocess.run(cmd, cwd=folder, env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                           timeout=180)
    if r.returncode != 0:
        raise RuntimeError("the new version fails its test: " + (r.stderr or "")[-500:])


def _unpack(archive, folder):
    with tarfile.open(archive) as t:
        t.extractall(folder, filter="data")      # refuses paths outside the folder
    inside = os.listdir(folder)
    if len(inside) != 1:
        raise ValueError("odd archive")
    return os.path.join(folder, inside[0])


def install(wanted, running, data):
    """Download, test and choose a version. Returns its number."""
    state = lanzador.State(data)
    os.makedirs(state.folder, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".nueva-", dir=state.folder) as tmp:
        archive = os.path.join(tmp, "codigo.tar.gz")
        size = 0
        with _open(CODE_URL) as r, open(archive, "wb") as f:
            while chunk := r.read(65536):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ValueError("archive too big")
                f.write(chunk)
        new = _unpack(archive, os.path.join(tmp, "codigo"))
        version = lanzador.version_of(new)
        if not version or newer(wanted, version):
            raise ValueError("the archive is not the published version")
        self_test(new)
        compileall.compile_dir(os.path.join(new, "app"), quiet=2)
        final = state.dir(version)
        if os.path.isdir(final):
            shutil.rmtree(final)         # left over from a version that did not work
        os.rename(new, final)
    if hasattr(os, "sync"):
        os.sync()                        # everything on the SD card before it is chosen
    state = lanzador.State(data)         # as it is now: the test takes a while
    state.activate(version, running)
    keep = {state.v["actual"], state.v["anterior"], running}
    for name in os.listdir(state.folder):
        if name not in keep and os.path.isdir(state.dir(name)):
            shutil.rmtree(state.dir(name), ignore_errors=True)
    return version


class Updater:
    """Driven from the main loop with tick(); downloads run in the background."""

    def __init__(self, settings, online, on_change=lambda: None):
        self.settings = settings
        self.online = online                 # function: is there internet?
        self.on_change = on_change
        self.running = lanzador.version_of(ajustes.REPO_DIR) or "0"
        # only when lanzador.py started this: on a PC there is nothing to update
        self.enabled = bool(os.environ.get("DVDPAPA_LANZADOR"))
        self.bad = lanzador.State(ajustes.data_dir()).v["malas"] if self.enabled else []
        self.latest = None
        self.ready = None                    # installed, waiting for a new start
        self.error = ""                      # why the last thing papá asked for failed
        self.doing = None                    # None, "checking" or "installing"
        self.job = None
        self.wanted = False                  # install what the check finds
        self.started = time.monotonic()
        self.next_check = self.started + FIRST_CHECK_S
        self.online_since = None
        self._confirmed = False

    # --- what the screens show ----------------------------------------------------
    @property
    def available(self):
        """Number of a new version that can be installed, or None."""
        ok = self.latest and newer(self.latest, self.ready or self.running) \
            and self.latest not in self.bad
        return self.latest if ok else None

    @property
    def show_chip(self):
        """Tell on the film list: only if it is not going to be installed by itself."""
        return bool(self.available) and not self.settings["update_auto"]

    # --- what papá (or Carlos) asks -------------------------------------------------
    def check(self, install=False):
        if self.doing or not self.enabled:
            self.wanted = self.wanted or (install and self.doing == "checking")
            return
        self.error, self.wanted = "", install
        self.doing = "checking"
        self.job = Job(fetch_latest)
        self.on_change()

    def _install(self):
        self.doing = "installing"
        self.job = Job(install, self.available, self.running, ajustes.data_dir())
        self.on_change()

    def set_schedule(self, **values):
        for key, value in values.items():
            self.settings[key] = value
        # a new hour counts from now on: do not start because it has already gone by today
        self.settings["update_last"] = time.time()

    # --- main loop --------------------------------------------------------------------
    def _clock_ok(self, now):
        """The Raspberry has no clock of its own: the hour comes from the internet."""
        return os.path.exists(CLOCK_FILE) or now - self.online_since > CLOCK_WAIT_S

    def due(self):
        s = self.settings
        if not s["update_auto"]:
            return False
        slot = last_slot(datetime.now(), s["update_day"], s["update_hour"])
        return slot.timestamp() > s["update_last"]

    def tick(self, now, quiet):
        """quiet: nothing important on screen (no film, no wifi being set up)."""
        if not self.enabled:
            return
        if not self._confirmed and now - self.started > CONFIRM_S:
            self._confirmed = True
            try:
                lanzador.State(ajustes.data_dir()).confirm(self.running)
            except OSError as e:
                print("update state:", e, flush=True)
        if self.job:
            if self.job.done:
                self._finished(now)
            return
        if not self.online():
            self.online_since = None
            return
        if self.online_since is None:
            self.online_since = now
        if not quiet or now < self.next_check:
            return
        if self._clock_ok(now) and self.due():
            self.check(install=True)
        elif self.latest is None or now - self.checked_at > CHECK_EVERY_S:
            self.check()

    checked_at = 0.0

    def _finished(self, now):
        job, self.job = self.job, None
        what, self.doing = self.doing, None
        self.next_check = now + 1
        if job.error:
            print(f"Update ({what}):", repr(job.error), flush=True)
            if what == "checking":
                self.error = "No he podido mirar si hay una versión nueva."
                self.next_check = now + RETRY_S
            else:
                self.error = "No he podido instalarla. Todo sigue como estaba."
                self._slot_done()
        elif what == "checking":
            self.latest, self.checked_at = job.result, now
            if self.wanted and self.available:
                self._install()
                return
            if self.wanted:
                self._slot_done()
        else:
            self.ready = job.result
            self._slot_done()
        self.wanted = False
        self.on_change()

    def _slot_done(self):
        """Not again until the next chosen day and hour."""
        if self.settings["update_auto"]:
            self.settings["update_last"] = time.time()
