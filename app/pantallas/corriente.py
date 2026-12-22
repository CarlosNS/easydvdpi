"""'Poca corriente': the chip on the film list and the screen that explains it."""

import pygame

from .. import estilo as E
from .. import teclas as T
from .base import Screen

CORAL = (0xFF, 0x8A, 0x65)      # warning colour, apart from the yellow focus
BOLT = [(0.55, 0), (0.1, 0.56), (0.45, 0.56), (0.3, 1), (0.9, 0.38), (0.53, 0.38), (0.75, 0)]


def bolt(p, x, y, h, colour):
    pygame.draw.polygon(p.surf, colour, [p.pt(x + a * h * 0.7, y + b * h) for a, b in BOLT])


def draw_chip(p, right, top, focused):
    """Pill left of the internet one. Returns its left edge."""
    label = "Poca corriente"
    size, h = 28, 58
    w = p.text_width(label, size, True) + 22 + 24 + 12 + 22
    x = right - w
    if focused:
        bg, fg, ring = E.YELLOW, E.ON_YELLOW, E.TEXT
    else:
        bg, fg, ring = None, CORAL, CORAL
    p.box(x, top, w, h, bg, radius=h / 2, border=4, border_color=ring)
    bolt(p, x + 22, top + 15, 28, fg)
    p.text(label, x + 22 + 24 + 12, top + h / 2, size, fg, bold=True, anchor="midleft")
    return x


class Corriente(Screen):
    ok_help = "volver a las películas"

    def __init__(self, app, back_to):
        super().__init__(app)
        self.back_to = back_to

    def on_action(self, a):
        if a in (T.OK, T.BACK):
            self.app.go(self.back_to)

    def _num(self, p, n, cx, cy):
        p.circle(cx, cy, 26, CORAL, width=4)
        p.text(str(n), cx, cy, 30, CORAL, bold=True, anchor="center")

    def draw(self, p):
        p.text("A la Raspberry le falta corriente", 64, 44, 54, E.TEXT, bold=True)
        p.text_block("Por eso el lector de DVD puede no leer o la película ir a saltos.",
                     64, 122, 620, 32, E.TEXT_SOFT)
        steps = [("Usa el cargador original.",
                  "El que lleva la frambuesa. Los de móvil no suelen bastar.", 46),
                 ("Si falla con el DVD, dale corriente aparte al lector.",
                  "Con su cable en Y o un ladrón USB con enchufe.", 90)]
        y = 226
        for n, (title, sub, gap) in enumerate(steps, 1):
            self._num(p, n, 90, y + 22)
            p.text_block(title, 136, y, 560, 34, E.TEXT, bold=True)
            p.text_block(sub, 136, y + gap, 560, 28, E.TEXT_SOFT)
            y += 150
        bw = p.text_width("Entendido", 34, True) + 120
        p.box(64, 560, bw, 70, E.YELLOW, radius=14, border=4, border_color=E.TEXT)
        p.text("Entendido", 64 + bw / 2, 595, 34, E.ON_YELLOW, bold=True, anchor="center")

        # drawing: charger -> Raspberry -> DVD drive
        p.box(760, 200, 460, 420, E.HELP_BG, radius=24)
        px, py = 960, 270
        p.box(px, py, 200, 130, (0x2E, 0x8B, 0x57), radius=16)
        p.text("Raspberry Pi", px + 100, py + 65, 28, E.TEXT, bold=True, anchor="center")
        pygame.draw.line(p.surf, CORAL, p.pt(880, py + 95), p.pt(px, py + 95), p.s(6))
        p.box(810, py + 60, 70, 70, E.TEXT, radius=12)
        bolt(p, 829, py + 72, 46, (0xC5, 0x1A, 0x4A))
        self._num(p, 1, 845, py + 172)
        pygame.draw.line(p.surf, E.TEXT_MUTED, p.pt(px + 100, py + 130), p.pt(px + 100, 490), p.s(5))
        p.box(px + 20, 490, 160, 80, E.BUTTON, radius=12, border=3, border_color=E.TEXT_MUTED)
        p.text("Lector DVD", px + 100, 530, 26, E.TEXT, bold=True, anchor="center")
        pygame.draw.line(p.surf, CORAL, p.pt(px + 180, 530), p.pt(px + 215, 530), p.s(5))
        self._num(p, 2, 925, 530)
