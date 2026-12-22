"""Subtitle size and dark background, with a live preview over a film-like scene."""

from .. import estilo as E
from .. import teclas as T
from .base import Screen, button_colours

SAMPLE = "Así se verán los subtítulos."


class Tamano(Screen):
    def __init__(self, app, back_to):
        super().__init__(app)
        self.back_to = back_to
        self.row = 0   # 0 = sizes, 1 = background yes/no
        self.size = app.settings["sub_size"]
        self.background = app.settings["sub_background"]

    def on_action(self, a):
        if a == T.UP:
            self.row = 0
        elif a == T.DOWN:
            self.row = 1
        elif a in (T.LEFT, T.RIGHT):
            step = -1 if a == T.LEFT else 1
            if self.row == 0:
                self.size = max(0, min(len(E.SUB_SIZES) - 1, self.size + step))
            else:
                self.background = a == T.LEFT   # "Sí" is on the left
        elif a in (T.OK, T.BACK):
            s = self.app.settings
            s["sub_size"] = self.size
            s["sub_background"] = self.background
            self.app.go(self.back_to)
            self.app.notice("Letra: " + E.SUB_SIZES[self.size][0])
            return
        else:
            return
        self.app.dirty = True

    def draw(self, p):
        p.scene()
        p.box(0, 0, 1280, 356, (8, 10, 14, 240))
        p.text("Tamaño de la letra de los subtítulos", 48, 30, 46, E.TEXT, bold=True)
        col_w = (1280 - 96 - 3 * 16) / 4
        for i, (name, _) in enumerate(E.SUB_SIZES):
            x = 48 + i * (col_w + 16)
            on = i == self.size
            bg, fg, _ring = button_colours(on)
            ring = E.TEXT if on and self.row == 0 else None
            p.box(x, 106, col_w, 150, bg, radius=14, border=4 if ring else 0, border_color=ring)
            sample = 30 + i * 14
            p.text("Aa", x + col_w / 2, 106 + 75 - 6 - (sample + 26 * 1.2 + 6) / 2 + sample / 2,
                   sample, fg, bold=True, anchor="center")
            p.text(name, x + col_w / 2, 106 + 75 + (sample + 6) / 2 - 4, 26, fg, bold=True,
                   anchor="midtop")
        y = 276
        w = p.text("Fondo oscuro detrás del texto:", 48, y + 10, 30, E.TEXT)
        x = 48 + w + 24
        for label, value in (("Sí", True), ("No", False)):
            on = value == self.background
            bg, fg, _ring = button_colours(on)
            ring = E.TEXT if on and self.row == 1 else None
            bw = p.text_width(label, 30, True) + 68
            p.box(x, y, bw, 56, bg, radius=12, border=4 if ring else 0, border_color=ring)
            p.text(label, x + bw / 2, y + 28, 30, fg, bold=True, anchor="center")
            x += bw + 16
        p.subtitle(SAMPLE, 624, E.SUB_SIZES[self.size][1], self.background)
