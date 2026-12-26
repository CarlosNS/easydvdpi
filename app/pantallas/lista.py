"""'Elige una película': 3x2 grid of covers, scrolling by rows when there are more."""

from .. import estilo as E
from .. import teclas as T
from .base import Screen, draw_cover

COLS, ROWS = 3, 2
GRID_X, GRID_Y = 56, 112
CARD_W, CARD_H, GAP = 372, 252, 26


class Lista(Screen):
    quiet = True

    def __init__(self, app, source, movies, focus=0):
        super().__init__(app)
        self.source = source
        self.movies = movies
        self.focus = focus
        self.first_row = 0
        self._fix_scroll()
        if app.library:
            from ..metadatos import Enricher
            Enricher(app.library, movies, on_change=lambda: setattr(app, "dirty", True))

    def _fix_scroll(self):
        row = self.focus // COLS
        if row < self.first_row:
            self.first_row = row
        elif row >= self.first_row + ROWS:
            self.first_row = row - ROWS + 1

    back_help = "apagar"

    def on_action(self, a):
        if a == T.BACK:
            from .apagar import Apagar
            self.app.go(Apagar(self.app, self))
            return
        n = len(self.movies)
        f = self.focus
        if f < 0:
            self._chip_key(a)
            return
        if a == T.LEFT and f % COLS > 0:
            f -= 1
        elif a == T.RIGHT and f % COLS < COLS - 1 and f + 1 < n:
            f += 1
        elif a == T.UP and f - COLS >= 0:
            f -= COLS
        elif a == T.UP:
            f = -1
        elif a == T.DOWN:
            if f + COLS < n:
                f += COLS
            elif f // COLS < (n - 1) // COLS:
                f = n - 1   # last row is shorter: go to its last film
        elif a == T.OK:
            from .ficha import Ficha
            self.app.go(Ficha(self.app, self, self.movies[f]))
            return
        if f != self.focus:
            self.focus = f
            if f >= 0:
                self._fix_scroll()
            self.app.dirty = True

    def _chips(self):
        """The pills at the top, from right to left: -1 internet, -2 'Poca corriente',
        -3 'Versión nueva' (never with low power: it is no time to update)."""
        if self.app.power.low:
            return [-1, -2]
        return [-1, -3] if self.app.updater.show_chip else [-1]

    def _chip_key(self, a):
        chips = self._chips()
        f = self.focus if self.focus in chips else -1     # it may have gone meanwhile
        at = chips.index(f)
        if a == T.OK:
            if f == -1:
                from .internet import Internet as Next
            elif f == -2:
                from .corriente import Corriente as Next
            else:
                from .actualizaciones import Actualizaciones as Next
            self.app.go(Next(self.app, self))
            return
        if a == T.DOWN:
            f = self.first_row * COLS
        elif a == T.LEFT:
            f = chips[min(at + 1, len(chips) - 1)]
        elif a == T.RIGHT:
            f = chips[max(at - 1, 0)]
        if f != self.focus:
            self.focus = f
            self.app.dirty = True

    @property
    def ok_help(self):
        return {-1: "conectar a internet", -2: "ver qué pasa", -3: "ver la versión nueva"}.get(self.focus, "ver la película")

    def draw(self, p):
        p.text("Elige una película", 56, 28, 52, E.TEXT, bold=True)
        n = len(self.movies)
        from .internet import draw_chip
        left = draw_chip(p, self.app.net_monitor.status, 1224, 26, self.focus == -1)
        if self.app.power.low:
            from .corriente import draw_chip as power_chip
            left = power_chip(p, left - 16, 26, self.focus == -2)
        elif self.app.updater.show_chip:
            from .actualizaciones import draw_chip as update_chip
            left = update_chip(p, left - 16, 26, self.focus == -3)
        count = f"{self.source.name} · {n} película" + ("" if n == 1 else "s")
        w = p.text_width(count, 30)
        if 56 + p.text_width("Elige una película", 52, True) + 40 + w + 30 < left:
            p.text(count, left - 30 - w, 46, 30, E.TEXT_SOFT)

        for slot in range(COLS * ROWS):
            i = self.first_row * COLS + slot
            if i >= n:
                break
            col, row = slot % COLS, slot // COLS
            x = GRID_X + col * (CARD_W + GAP)
            y = GRID_Y + row * (CARD_H + GAP)
            self._card(p, self.movies[i], x, y, i == self.focus)

        # small arrows when there are more rows above or below
        total_rows = (n + COLS - 1) // COLS
        if self.first_row > 0:
            self._arrow(p, 1252, GRID_Y + 20, up=True)
        if self.first_row + ROWS < total_rows:
            self._arrow(p, 1252, GRID_Y + 2 * CARD_H + GAP - 20, up=False)

    def _card(self, p, m, x, y, focused):
        if focused:
            grow = 0.03
            gx, gy = CARD_W * grow / 2, CARD_H * grow / 2
            p.box(x - gx, y - gy, CARD_W + 2 * gx, CARD_H + 2 * gy, E.CARD_FOCUS, radius=18,
                  border=6, border_color=E.YELLOW)
        draw_cover(p, m, x + 18, y + 18, 146, 216, 19, 16, 8)
        tx, tw = x + 182, CARD_W - 182 - 18
        title_lines = p.wrap(m.title, 28, True, tw, max_lines=5)
        h = len(title_lines) * 28 * 1.18 + (8 + 24 * 1.2 if m.year else 0)
        resume = self.app.progress.get(m)
        if resume:
            from ..progreso import left_lines
            left = left_lines(resume["left"], lambda t: p.text_width(t, 24, bold=True) <= tw)
            h += 8 + len(left) * 24 * 1.15
        ty = y + (CARD_H - h) / 2
        ty += p.text_block(m.title, tx, ty, tw, 28, E.TEXT, bold=True, line_h=1.18, max_lines=5)
        if m.year:
            p.text(m.year, tx, ty + 8, 24, (255, 255, 255, 204))
            ty += 8 + 24 * 1.2
        if resume:
            for i, line in enumerate(left):
                p.text(line, tx, ty + 8 + i * 24 * 1.15, 24, E.YELLOW, bold=True)
            # thin bar on the cover: how much has been seen
            total = resume.get("total") or (resume["left"] + resume["pos"])
            done = max(0.04, min(1.0, 1 - resume["left"] / max(1, total)))
            p.box(x + 18, y + 18 + 216 - 10, 146, 10, (0, 0, 0, 170))
            p.box(x + 18, y + 18 + 216 - 10, 146 * done, 10, E.YELLOW)

    def _arrow(self, p, cx, cy, up):
        import pygame
        s = 14
        pts = [(cx - s, cy + s / 2), (cx + s, cy + s / 2), (cx, cy - s / 2)] if up else \
              [(cx - s, cy - s / 2), (cx + s, cy - s / 2), (cx, cy + s / 2)]
        pygame.draw.polygon(p.surf, E.YELLOW, [p.pt(*q) for q in pts])
