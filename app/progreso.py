"""Where papá left each film, so he can carry on ("Seguir viendo") and the list can
say how much is left. Keyed by file name + size, so it survives re-plugging."""

import json
import os
import time

from . import ajustes

MIN_WATCHED_S = 180       # less than this is a false start: not remembered
MIN_LEFT_S = 180          # this close to the end counts as finished
MIN_LEFT_FRACTION = 0.05


def film_key(movie):
    try:
        size = os.path.getsize(movie.parts[0])
    except OSError:
        size = 0
    return f"{movie.filename}|{size}"


def worth_keeping(watched, left, total):
    if watched < MIN_WATCHED_S:
        return False
    if left < MIN_LEFT_S or (total and left < total * MIN_LEFT_FRACTION):
        return False
    return True


class Progress:
    def __init__(self, folder=None):
        self.path = os.path.join(folder or ajustes.data_dir(), "progreso.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def get(self, movie):
        """dict(part, pos, left) or None."""
        return self.data.get(film_key(movie))

    def record(self, movie, part, pos, part_duration):
        """Save the current point; forgets it when it is a false start or the end."""
        n = len(movie.parts)
        if not part_duration:
            return
        # films split in parts: estimate the rest from the current part's length
        watched = part * part_duration + pos
        total = n * part_duration
        left = total - watched
        key = film_key(movie)
        if worth_keeping(watched, left, total):
            self.data[key] = {"part": part, "pos": round(pos), "left": round(left),
                              "total": round(total),
                              "ts": int(time.time())}
        elif key in self.data and (left < MIN_LEFT_S or left < total * MIN_LEFT_FRACTION):
            del self.data[key]          # finished: next time it starts from the beginning
        else:
            return
        self._save()

    def forget(self, movie):
        if self.data.pop(film_key(movie), None) is not None:
            self._save()

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)


def left_lines(seconds, fits):
    """'Quedan 1 h 12 min' on one line, or broken after 'Quedan' (never mid-time)."""
    t = left_text(seconds)
    return [t] if fits(t) else ["Quedan", t[len("Quedan "):]]


def left_text(seconds):
    mins = max(1, round(seconds / 60))
    h, m = divmod(mins, 60)
    if h:
        return f"Quedan {h} h {m} min" if m else f"Quedan {h} h"
    return f"Quedan {m} min"
