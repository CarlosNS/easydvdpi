"""Small key-like sounds for the menus: moving, accepting and going back.

They are made here with a formula, so there are no sound files (nor licences) to ship.
On the Pi only one program can use the TV's sound, so it is let go before each film."""

import array
import math
import os
import random
import threading
import time

import pygame

RATE = 48000
VOLUME = 0.22          # quiet next to a film's voices
RETRY_S = 10           # TV unplugged or sound busy: try again, but not on every key

# name: [(starts at s, pitch in Hz, lasts s, strength)]
SOUNDS = {
    "move": [(0, 1150, 0.030, 0.7)],
    "ok": [(0, 780, 0.045, 0.9), (0.060, 1170, 0.070, 1.0)],
    "back": [(0, 780, 0.045, 0.9), (0.060, 520, 0.070, 1.0)],
}


def samples(notes):
    """16-bit stereo: each note is a tiny knock (the key) plus a tone that dies quickly."""
    total = int(RATE * (max(start + length for start, _, length, _ in notes) + 0.01))
    wave = [0.0] * total
    noise = random.Random(7)
    for start, pitch, length, strength in notes:
        first = int(start * RATE)
        n = int(length * RATE)
        for i in range(n):
            t = i / RATE
            fade = min(1.0, i / 48) * math.exp(-5 * i / n) * min(1.0, (n - i) / 96)
            tone = math.sin(2 * math.pi * pitch * t) + 0.3 * math.sin(4 * math.pi * pitch * t)
            knock = noise.uniform(-1, 1) * math.exp(-t * 900)
            wave[first + i] += strength * fade * (0.65 * tone + 0.5 * knock)
    out = array.array("h")
    for v in wave:
        s = int(max(-1.0, min(1.0, v * VOLUME)) * 32767)
        out.extend((s, s))
    return out.tobytes()


class Sounds:
    """Never gets in the way: with no sound output, the menus just stay silent."""

    def __init__(self, enabled=True, device=None):
        self.enabled = enabled
        self.device = device            # Pi: function giving the ALSA name of the TV
        self._lock = threading.Lock()   # opening takes a moment: done in the background
        self._wanted = False
        self._ready = {}
        self._last_try = -RETRY_S
        self._data = None

    def open(self):
        """Menus on screen. Kept open meanwhile: TVs swallow the start of a new sound."""
        if self.enabled:
            self._wanted = True
            self._last_try = time.monotonic()
            threading.Thread(target=self._open, daemon=True).start()

    def _open(self):
        with self._lock:
            if not self._wanted or self._ready:
                return
            try:
                if self.device:
                    os.environ["SDL_AUDIODRIVER"] = "alsa"
                    os.environ["AUDIODEV"] = self.device()
                pygame.mixer.init(RATE, -16, 2, 1024, allowedchanges=0)
                if self._data is None:
                    self._data = {name: samples(notes) for name, notes in SOUNDS.items()}
                self._ready = {n: pygame.mixer.Sound(buffer=d) for n, d in self._data.items()}
            except (pygame.error, OSError) as e:
                print("Menu sounds:", e, flush=True)
                pygame.mixer.quit()

    def play(self, name):
        sound = self._ready.get(name)
        if sound:
            pygame.mixer.stop()         # fast keys: the new one replaces the old one
            sound.play()
        elif self._wanted and time.monotonic() - self._last_try > RETRY_S:
            self.open()

    def close(self):
        """Before a film: let the last sound finish, then leave the output free for mpv."""
        self._wanted = False
        with self._lock:
            if not self._ready:
                return
            end = time.monotonic() + 0.25
            while pygame.mixer.get_busy() and time.monotonic() < end:
                time.sleep(0.01)
            self._ready = {}
            pygame.mixer.quit()
