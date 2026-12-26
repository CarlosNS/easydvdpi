"""Film detail: cover, title and the big buttons."""

import threading

from .. import estilo as E
from .. import medios
from .. import teclas as T
from .base import Screen, button_colours, draw_cover

BUTTONS = [("play", "Ver película"), ("size", "Tamaño de los subtítulos"),
           ("search", "Buscar subtítulos"), ("back", "Volver a la lista")]


class Ficha(Screen):
    quiet = True
    ok_help = "aceptar"

    def __init__(self, app, lista, movie, focus=0):
        super().__init__(app)
        self.lista = lista
        self.movie = movie
        self.focus = focus
        self._ids = None

    def on_enter(self):
        # duration and subtitle tracks, without blocking the screen
        if not self.movie.probed:
            def run():
                medios.probe(self.movie)
                self.app.dirty = True
            threading.Thread(target=run, daemon=True).start()

    def buttons(self):
        """[(id, label)]: a started film gets 'carry on' first and 'from the start' second;
        'Sinopsis' only when TMDB gave one."""
        out = self._play_buttons()
        if self.movie.overview:
            out.append(("plot", "Sinopsis"))
        out += BUTTONS[1:]
        ids = [i for i, _ in out]
        if self._ids and ids != self._ids and self.focus < len(self._ids):
            # the summary arrived while papá was here: keep the same button chosen
            old = self._ids[self.focus]
            self.focus = ids.index(old) if old in ids else 0
        self._ids = ids
        return out

    def _play_buttons(self):
        m = self.movie
        resume = self.app.progress.get(m)
        if not resume:
            return BUTTONS[:1]
        from .reproduccion import clock
        at = clock(resume["pos"])
        label = f"Seguir viendo (desde {at})" if len(m.parts) == 1 \
            else f"Seguir viendo (parte {resume['part'] + 1}, desde {at})"
        return [("resume", label), ("restart", "Ver desde el principio")]

    def on_action(self, a):
        n = len(self.buttons())
        self.focus = min(self.focus, n - 1)
        if a == T.UP and self.focus > 0:
            self.focus -= 1
        elif a == T.DOWN and self.focus < n - 1:
            self.focus += 1
        elif a == T.BACK:
            self.app.go(self.lista)
            return
        elif a == T.OK:
            self._press()
            return
        else:
            return
        self.app.dirty = True

    def _press(self):
        action = self.buttons()[self.focus][0]
        if action == "resume":
            self.app.play(self.movie, self, resume=self.app.progress.get(self.movie))
        elif action in ("play", "restart"):
            if action == "restart":
                self.app.progress.forget(self.movie)   # papá chose to start over
                self.focus = 0
            self.app.play(self.movie, self)
        elif action == "plot":
            from .sinopsis import Sinopsis
            self.app.go(Sinopsis(self.app, self, self.movie))
        elif action == "size":
            from .tamano import Tamano
            self.app.go(Tamano(self.app, back_to=self))
        elif action == "search":
            from .buscar import Buscar
            self.app.go(Buscar(self.app, self, self.movie))
        else:
            self.app.go(self.lista)

    def subtitles_text(self):
        m = self.movie
        if m.chosen_sub:
            return "Subtítulos: bajados de internet"
        if m.subtitle_files or (m.sub_tracks or 0) > 0:
            return "Subtítulos: sí"
        if m.sub_tracks == 0:
            return "Subtítulos: no"
        return None

    def draw(self, p):
        m = self.movie
        draw_cover(p, m, 64, 48, 330, 490, 40, 26, 14)
        x, w = 450, 766
        y = 48
        y += p.text_block(m.title, x, y, w, 52, E.TEXT, bold=True, line_h=1.1, max_lines=2)
        y += 18
        meta = [v for v in (m.year, m.duration_text, self.subtitles_text()) if v]
        if meta:
            p.text(" · ".join(meta), x, y, 30, E.TEXT_SOFT)
            y += 36
        y += 18 + 8
        buttons = self.buttons()
        self.focus = min(self.focus, len(buttons) - 1)
        # five or six buttons: less padding so all fit above the help bar
        pad, gap = {5: (16, 12), 6: (8, 9)}.get(len(buttons), (24, 14))
        for i, (_, label) in enumerate(buttons):
            bg, fg, ring = button_colours(i == self.focus)
            h = 32 * 1.2 + pad + 8
            p.box(x, y, w, h, bg, radius=14, border=4 if ring else 0, border_color=ring)
            p.text(label, x + 32, y + h / 2, 32, fg, bold=True, anchor="midleft")
            y += h + gap
        y += 4
        name = m.filename if len(m.parts) == 1 else f"{m.filename} (+{len(m.parts) - 1})"
        if y + 24 < 646:      # six buttons and a long title leave no room above the help bar
            p.text_block("Archivo original: " + name, x, y, w, 20, E.TEXT_MUTED, max_lines=1)
