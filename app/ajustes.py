"""Where the app keeps its data, and the settings papá chooses (saved for good)."""

import json
import os
import sys

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def data_dir():
    if os.environ.get("DVDPAPA_DATOS"):
        d = os.environ["DVDPAPA_DATOS"]
    elif sys.platform.startswith("linux") and not os.path.exists(os.path.join(REPO_DIR, ".datos")):
        d = os.path.expanduser("~/.local/share/dvdpapa")
    else:
        # PC tests: keep everything inside the project folder (ignored by git)
        d = os.path.join(REPO_DIR, ".datos")
    os.makedirs(d, exist_ok=True)
    return d


class Settings:
    DEFAULTS = {
        "sub_size": 2,          # index into estilo.SUB_SIZES ("Grande")
        "sub_background": True,  # dark box behind subtitles
        "menu_sounds": True,     # small key sounds in the menus
        "update_auto": True,     # install new versions by itself (app/actualizar.py)
        "update_day": 0,         # 0 = any day, 1 = Monday … 7 = Sunday
        "update_hour": 4,
        "update_last": 0,        # when it last did it (seconds, as time.time())
    }

    def __init__(self):
        self.path = os.path.join(data_dir(), "ajustes.json")
        self.values = dict(self.DEFAULTS)
        try:
            with open(self.path, encoding="utf-8") as f:
                self.values.update(json.load(f))
        except (OSError, ValueError):
            pass

    def __getitem__(self, key):
        return self.values[key]

    def __setitem__(self, key, value):
        self.values[key] = value
        self.save()

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.values, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)  # atomic, safe if the power goes


def load_config():
    """Optional config.json in the data folder, for things like extra mpv options."""
    try:
        with open(os.path.join(data_dir(), "config.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}
