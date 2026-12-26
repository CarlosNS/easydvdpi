"""Waiting screens: 'Enchufa…' and 'Leyendo…'."""

import pygame

from .. import estilo as E
from .. import medios
from .base import Screen

TEXTS = {
    "none": ("Enchufa el lector de DVD\no una memoria USB",
             "No hace falta pulsar nada. En cuanto lo enchufes, las películas aparecerán solas."),
    "nodisc": ("Mete un disco en el lector",
               "Cuando el disco esté dentro, las películas aparecerán solas."),
    "empty": ("No he encontrado películas",
              "Prueba con otro disco o con otra memoria USB."),
}


def _usb_icon(p, cx, cy, size, colour):
    """The prototype's USB stick icon (24x24 viewBox, stroke 1.4)."""
    k = size / 24
    x0, y0 = cx - size / 2, cy - size / 2
    stroke = 1.4 * k
    p.box(x0 + 7 * k, y0 + 2 * k, 10 * k, 7 * k, None, radius=1 * k, border=stroke,
          border_color=colour)
    p.circle(x0 + 9.6 * k, y0 + 5 * k, 0.9 * k, colour)
    p.circle(x0 + 14.4 * k, y0 + 5 * k, 0.9 * k, colour)
    r = p.rect(x0 + 5 * k, y0 + 9 * k, 14 * k, 13 * k)
    pygame.draw.rect(p.surf, colour, r, width=max(1, p.s(stroke)),
                     border_bottom_left_radius=p.s(4 * k), border_bottom_right_radius=p.s(4 * k))


def _disc_icon(p, cx, cy, size, colour):
    k = size / 24
    p.circle(cx, cy, 10 * k, colour, width=1.4 * k)
    p.circle(cx, cy, 3 * k, colour, width=1.4 * k)
    p.circle(cx, cy, 0.8 * k, colour)


class Enchufa(Screen):
    """Nothing to read: ask to plug something in (or to insert a disc)."""

    quiet = True

    def __init__(self, app, reason="none"):
        super().__init__(app)
        self.reason = reason

    def on_action(self, a):
        # nothing else to do here, so OK opens the internet settings
        from .. import teclas as T
        if a == T.OK:
            from .internet import Internet
            self.app.go(Internet(self.app, Enchufa(self.app, self.reason)))
        elif a == T.BACK:
            from .apagar import Apagar
            self.app.go(Apagar(self.app, Enchufa(self.app, self.reason)))

    def draw(self, p):
        from .internet import draw_chip
        draw_chip(p, self.app.net_monitor.status, 1240, 30, False, hint=True)
        title, sub = TEXTS[self.reason]
        lines = title.count("\n") + 1
        title_h = lines * 64 * 1.15
        sub_lines = p.wrap(sub, 38, False, 960)
        sub_h = len(sub_lines) * 38 * 1.35
        total = 200 + 36 + title_h + 36 + sub_h
        y = (720 - total) / 2
        if self.reason == "nodisc":
            _disc_icon(p, 640, y + 100, 200, E.YELLOW)
        else:
            _usb_icon(p, 640, y + 100, 200, E.YELLOW)
        y += 236
        for i, line in enumerate(title.split("\n")):
            p.text(line, 640, y + i * 64 * 1.15, 64, E.TEXT, bold=True, anchor="midtop")
        y += title_h + 36
        p.text_block(sub, 160, y, 960, 38, E.TEXT_SOFT, line_h=1.35, align="center")


class Leyendo(Screen):
    """A device is being mounted / scanned. Moves on to the film list by itself."""

    animated = True
    MIN_TIME = 1.5   # seconds, so the screen never just flickers
    BAR_TIME = 2.6

    def __init__(self, app, source=None, kind="usb"):
        super().__init__(app)
        self.source = source
        self.kind = source.kind if source else kind
        self.t = 0.0
        self.scanner = medios.Scanner(source, app.library, app.sub_memory) if source else None

    def update(self, dt):
        self.t += dt
        if self.scanner and self.scanner.done and self.t >= self.MIN_TIME:
            movies = self.scanner.result
            from .lista import Lista
            if movies:
                self.app.go(Lista(self.app, self.source, movies))
            else:
                self.app.go(Enchufa(self.app, "empty"))

    def draw(self, p):
        text = "Leyendo el disco…" if self.kind == "disco" else "Leyendo la memoria USB…"
        # block: spinner 150, gap 44, title ~82, gap 44, bar 28, gap 44, text ~46
        y = (720 - (150 + 44 + 82 + 44 + 28 + 44 + 46)) / 2
        p.spinner(640, y + 75, 70, 10, self.t)
        y += 150 + 44
        p.text(text, 640, y, 68, E.TEXT, bold=True, anchor="midtop")
        y += 82 + 44
        p.box(260, y, 760, 28, E.CARD_FOCUS, radius=14)
        x = min(self.t / self.BAR_TIME, 1.0)
        eased = x * x * (3 - 2 * x)
        p.box(260, y, 760 * (0.04 + 0.92 * eased), 28, E.YELLOW, radius=14)
        y += 28 + 44
        p.text("Espera un momento, por favor.", 640, y, 38, E.TEXT_SOFT, anchor="midtop")
