"""Starts the newest version of the player that works. The service runs this file:

    python3 lanzador.py --pantalla-completa

The folder it lives in is the version installed by hand: updates never touch it, so there
is always something to go back to. Updates (app/actualizar.py) go to the data folder,
versiones/<number>/, and versiones/estado.json says which one to use. A new version that
does not hold for a while (it calls State.confirm) is dropped and the one before returns.

Only the standard library, and as little as possible: if this fails, nothing starts."""

import json
import os
import re
import sys

TRIES_NEW = 2        # starts without a confirmation before giving a new version up
TRIES_KNOWN = 5      # ...one that had worked before (papá may just unplug it soon)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def parse(text):
    """'1.2' -> (1, 2). None if it is not a version number."""
    text = (text or "").strip()
    return tuple(int(n) for n in text.split(".")) if re.fullmatch(r"\d+(\.\d+){0,3}", text) else None


def version_of(folder):
    """The version number (text) of a folder with the player, or None if it is not whole."""
    try:
        with open(os.path.join(folder, "VERSION"), encoding="utf-8") as f:
            text = f.read().strip()
        if parse(text) and os.path.getsize(os.path.join(folder, "app", "__main__.py")):
            return text
    except (OSError, ValueError):
        pass
    return None


class State:
    DEFAULTS = {"actual": None,         # version to use; None = the one installed by hand
                "anterior": None,       # the one to go back to; None = same
                "intentos": 0,          # starts since it last proved to work
                "confirmada": False,    # it has worked at least once
                "malas": []}            # new versions that did not work

    def __init__(self, data):
        self.folder = os.path.join(data, "versiones")
        self.path = os.path.join(self.folder, "estado.json")
        self.v = dict(self.DEFAULTS, malas=[])
        try:
            with open(self.path, encoding="utf-8") as f:
                self.v.update(json.load(f))
        except (OSError, ValueError, TypeError):
            pass

    def save(self):
        os.makedirs(self.folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.v, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)       # atomic, safe if the power goes

    def dir(self, version):
        return os.path.join(self.folder, version)

    def activate(self, version, running):
        """Use this version from the next start on; running is the one that works now."""
        before = running if version_of(self.dir(running)) == running else None
        self.v.update(actual=version, anterior=before, intentos=0, confirmada=False)
        self.save()

    def confirm(self, version):
        """This version has started and works."""
        if self.v["actual"] == version and (self.v["intentos"] or not self.v["confirmada"]):
            self.v.update(intentos=0, confirmada=True)
            self.save()

    def choose(self, base):
        """The folder to start, counting this start."""
        base_version = parse(version_of(base)) or (0,)
        while self.v["actual"]:
            version, known = self.v["actual"], self.v["confirmada"]
            folder = self.dir(version)
            whole = version_of(folder) == version
            if whole and parse(version) <= base_version:
                break                    # a newer one was installed by hand
            if whole and self.v["intentos"] < (TRIES_KNOWN if known else TRIES_NEW):
                self.v["intentos"] += 1
                self.save()
                return folder
            if whole and not known:
                self.v["malas"] = (self.v["malas"] + [version])[-10:]
            print(f"Version {version} does not start: going back", flush=True)
            self.v.update(actual=self.v["anterior"], anterior=None, intentos=0, confirmada=True)
            self.save()
        return base


def data_dir():
    """As app/ajustes.py, but seen from the folder installed by hand."""
    if os.environ.get("DVDPAPA_DATOS"):
        return os.environ["DVDPAPA_DATOS"]
    own = os.path.join(BASE_DIR, ".datos")
    return own if os.path.exists(own) else os.path.expanduser("~/.local/share/dvdpapa")


def start(args):
    data = data_dir()
    try:
        folder = State(data).choose(BASE_DIR)
    except Exception as e:               # full or damaged SD card, odd state file...
        print("Launcher:", e, flush=True)
        folder = BASE_DIR
    os.environ["DVDPAPA_DATOS"] = data
    os.environ["DVDPAPA_LANZADOR"] = os.path.abspath(__file__)
    os.chdir(folder)
    os.execv(sys.executable, [sys.executable, "-m", "app"] + args)


if __name__ == "__main__":
    start(sys.argv[1:])
