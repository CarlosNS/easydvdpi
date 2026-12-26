"""'Sinopsis': what the film is about, full screen and in big letters. The text comes
from TMDB with the cover and is kept, so it also works without internet."""

from .. import estilo as E
from .. import teclas as T
from .base import Screen

SIZE, STEP, WIDTH, BOTTOM = 36, 50, 1152, 632


class Sinopsis(Screen):
    quiet = True
    def __init__(self, app, back_to, movie):
        super().__init__(app)
        self.back_to = back_to
        self.movie = movie
        self.page = 0
        self.pages = 1          # known once drawn (it depends on the font)

    @property
    def help_parts(self):
        parts = [("OK", "volver a la película")]
        if self.pages > 1:
            parts.insert(0, ("Flechas", "leer más"))
        return parts

    def on_action(self, a):
        if a in (T.OK, T.BACK):
            self.app.go(self.back_to)
        elif a in (T.DOWN, T.RIGHT) and self.page < self.pages - 1:
            self.page += 1
        elif a in (T.UP, T.LEFT) and self.page > 0:
            self.page -= 1
        self.app.dirty = True

    def draw(self, p):
        m = self.movie
        y = 44 + p.text_block(m.title, 64, 44, WIDTH, 52, E.TEXT, bold=True, line_h=1.1, max_lines=2)
        meta = " · ".join(v for v in (m.year, m.duration_text) if v)
        if meta:
            p.text(meta, 64, y + 10, 30, E.TEXT_SOFT)
            y += 46
        y += 24
        lines = p.wrap(m.overview, SIZE, False, WIDTH)
        fit = int((BOTTOM - y) // STEP)
        if len(lines) > fit:
            fit -= 1            # the last line says which page this is
        self.pages = max(1, -(-len(lines) // fit))
        self.page = min(self.page, self.pages - 1)
        for i, line in enumerate(lines[self.page * fit:(self.page + 1) * fit]):
            p.text(line, 64, y + i * STEP, SIZE, E.TEXT)
        if self.pages > 1:
            p.text(f"Página {self.page + 1} de {self.pages}", 1216, 596, 30, E.YELLOW,
                   bold=True, anchor="topright")
