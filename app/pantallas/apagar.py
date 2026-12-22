"""'¿Apagar el reproductor?': a clean switch-off, so the SD card never suffers."""

import subprocess
import sys
import time

import pygame

from .. import estilo as E
from .. import teclas as T
from .base import Screen, button_colours

READ_S = 4        # time to read "Apagando…" before the picture goes
CHOICES = ["No, seguir aquí", "Sí, apagar"]


def power_icon(p, cx, cy, r):
    # a ring with the top cut out (pygame's arcs come out full of holes)
    p.circle(cx, cy, r, E.YELLOW, width=9)
    pygame.draw.polygon(p.surf, E.BG, [p.pt(cx, cy), p.pt(cx - r * 0.75, cy - r - 4),
                                       p.pt(cx + r * 0.75, cy - r - 4)])
    p.box(cx - 4.5, cy - r - 8, 9, r, E.YELLOW, radius=4)


def power_off():
    """True if the system accepted. Never on a PC."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        return subprocess.run(["systemctl", "poweroff"], stdin=subprocess.DEVNULL,
                              timeout=15).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class Apagar(Screen):
    def __init__(self, app, back_to):
        super().__init__(app)
        self.back_to = back_to
        self.focus = 0            # one stray OK does nothing

    help_parts = [("Flechas", "elegir"), ("OK", "aceptar"), ("Atrás", "seguir aquí")]

    def on_action(self, a):
        if a == T.BACK or (a == T.OK and self.focus == 0):
            self.app.go(self.back_to)
        elif a == T.OK:
            self.app.go(Apagando(self.app, self.back_to))
        elif a in (T.LEFT, T.RIGHT):
            self.focus = 0 if a == T.LEFT else 1
        self.app.dirty = True

    def draw(self, p):
        power_icon(p, 640, 118, 46)
        p.text("¿Apagar el reproductor?", 640, 196, 60, E.TEXT, bold=True, anchor="midtop")
        p.text_block("Para volver a encenderlo tendrás que desenchufarlo de la corriente "
                     "y enchufarlo otra vez.", 190, 288, 900, 36, E.TEXT_SOFT, line_h=1.35,
                     align="center")
        for i, label in enumerate(CHOICES):
            x = 150 + i * 510
            bg, fg, ring = button_colours(i == self.focus)
            p.box(x, 440, 470, 110, bg, radius=16, border=4 if ring else 0, border_color=ring)
            p.text(label, x + 235, 495, 42, fg, bold=True, anchor="center")


class Apagando(Screen):
    keeps_screen = True           # pulling the stick out now must not change the screen

    def __init__(self, app, back_to):
        super().__init__(app)
        self.back_to = back_to
        self.at = time.monotonic() + READ_S
        self.asked = False

    def update(self, dt):
        if self.asked or time.monotonic() < self.at:
            return
        self.asked = True
        if not self.app.power_off():
            self.app.go(self.back_to)
            self.app.notice("No se ha podido apagar")

    def draw(self, p):
        power_icon(p, 640, 210, 46)
        p.text("Apagando…", 640, 300, 64, E.TEXT, bold=True, anchor="midtop")
        p.text_block("Cuando la tele diga que no hay señal, ya puedes desenchufarlo.",
                     190, 400, 900, 38, E.TEXT_SOFT, line_h=1.35, align="center")
