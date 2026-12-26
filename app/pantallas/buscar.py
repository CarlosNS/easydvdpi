"""'Subtítulos para «…»': search OpenSubtitles and put the chosen ones on.

SearchFlow holds the logic and is shared by the screen drawn with pygame (from the
film's detail page) and by the version drawn over the video (from the in-film menu)."""

from .. import estilo as E
from .. import sincro
from .. import subtitulos
from .. import teclas as T
from .base import Screen, button_colours


ASK_TITLE = "¿Los ajusto a tu película?"
ASK_LINES = ["Así las frases salen justo cuando hablan.",
             "Tengo que escuchar trozos de la película y tarda un poco."]
ASK_CHOICES = [("Sí, ajustarlos", "Un par de minutos"),
               ("No, ponerlos ya", "Se pueden ajustar luego")]
CANCEL_SYNC = "Cancelar y ponerlos sin ajustar"
ASK_HELP = [("Flechas", "elegir"), ("OK", "aceptar"), ("Atrás", "ponerlos sin ajustar")]


class SearchFlow:
    def __init__(self, app, movie):
        self.app = app
        self.movie = movie
        self.focus = 0
        self.results = []
        self.message = ""
        self.finished = None      # path of the downloaded file once done
        self.cancelled = False
        self._needs_sync = False
        self._downloaded = None
        self.ask_focus = 0
        self.done_text = "Subtítulos puestos"
        self.progress = None     # while fitting them to the film
        self._shown = None
        self.client = subtitulos.Client()
        if not self.client.available:
            self.state = "message"
            self.message = "Falta la clave de OpenSubtitles para buscar subtítulos."
            self.job = None
        else:
            self.state = "searching"
            self.job = subtitulos.Job(self.client.search, movie)

    def update(self):
        """Returns True when something on screen changed."""
        if self.state == "syncing" and self.job and self._shown != (self.progress.percent, self.progress.text):
            self._shown = (self.progress.percent, self.progress.text)
            if not self.job.done:
                return True
        if not self.job or not self.job.done:
            return False
        job, self.job = self.job, None
        if self.state == "syncing":
            # fitted copy if it worked; the downloaded file as it came if not
            if job.error:
                self.done_text = "Puestos, pero no he podido ajustarlos"
            self._use(job.result["path"] if not job.error else self._downloaded)
            return True
        if job.error:
            self.state, self.message = "message", subtitulos.error_text(job.error)
        elif self.state == "searching":
            self.results = job.result or []
            if self.results:
                self.state, self.focus = "results", 0
            else:
                self.state = "message"
                self.message = "No he encontrado subtítulos en español para esta película."
        elif self.state == "downloading":
            path = job.result
            # not made for this exact file: offer to fit it to the film by listening
            if self._needs_sync and sincro.available() and len(self.movie.parts) == 1:
                self.state = "asking"
                self._downloaded = path
                return True
            self._use(path)
        return True

    def _answer(self, yes):
        if not yes:
            self._use(self._downloaded)
            return
        self.state = "syncing"
        self.progress = sincro.Progress()
        self.job = subtitulos.Job(sincro.sync, self.movie.parts[0], self._downloaded, None,
                                  self.progress)

    def cancel_sync(self):
        if self.state == "syncing" and self.job:
            self.job = None
            self.progress.cancel()

    def _use(self, path):
        self.app.sub_memory.set(self.movie, path)
        self.movie.chosen_sub = path
        if path not in self.movie.subtitle_files:
            self.movie.subtitle_files.append(path)
        self.finished = path

    def on_action(self, a):
        """Returns 'close' when the flow should end."""
        if self.state == "syncing":
            if a in (T.OK, T.BACK):      # the download is not lost: used as it came
                self.cancel_sync()
                self.done_text = "Subtítulos puestos sin ajustar"
                self._use(self._downloaded)
            return None
        if self.state == "asking":
            if a in (T.LEFT, T.RIGHT):
                self.ask_focus = 0 if a == T.LEFT else 1
            elif a in (T.OK, T.BACK):
                self._answer(a == T.OK and self.ask_focus == 0)
            return None
        if a == T.BACK:
            self.cancelled = True
            return "close"
        if self.state == "message" and a == T.OK:
            return "close"
        if self.state != "results":
            return None
        if a == T.UP:
            self.focus = max(0, self.focus - 1)
        elif a == T.DOWN:
            self.focus = min(len(self.results) - 1, self.focus + 1)
        elif a == T.OK:
            self.state = "downloading"
            self._needs_sync = self.results[self.focus].get("note") != "Encaja con tu archivo"
            folder = self.app.sub_memory.folder
            self.job = subtitulos.Job(self.client.download, self.results[self.focus], folder)
        return None

    @property
    def busy_text(self):
        return {"searching": "Buscando en internet…",
                "downloading": "Bajando los subtítulos…",
                "syncing": "Ajustándolos a tu película…"}.get(self.state)


class Buscar(Screen):
    def __init__(self, app, back_to, movie):
        super().__init__(app)
        self.back_to = back_to
        self.flow = SearchFlow(app, movie)
        self.t = 0.0

    @property
    def animated(self):
        # while listening only the bar moves: leave the processor to that
        return self.flow.busy_text is not None and self.flow.state != "syncing"

    @property
    def ok_help(self):
        return "ponerlos" if self.flow.state == "results" else ("aceptar" if self.flow.state == "message" else None)

    @property
    def help_parts(self):
        if self.flow.state == "syncing":
            return [("OK", "cancelar")]
        return ASK_HELP if self.flow.state == "asking" else None

    def on_leave(self):
        self.flow.cancel_sync()

    def update(self, dt):
        self.t += dt
        if self.flow.update():
            self.app.dirty = True
        if self.flow.finished:
            self.app.go(self.back_to)
            self.app.notice(self.flow.done_text)

    def on_action(self, a):
        if self.flow.on_action(a) == "close":
            self.app.go(self.back_to)
        self.app.dirty = True

    def draw(self, p):
        f = self.flow
        if f.state == "asking":
            self._draw_question(p)
            return
        p.text_block(f"Subtítulos para «{f.movie.title}»", 64, 48, 1152, 54, E.TEXT, bold=True,
                     line_h=1.1, max_lines=2)
        if f.state == "syncing":
            p.text(f.busy_text, 64, 210, 42, E.TEXT)
            p.box(64, 290, 1152, 36, E.BUTTON, radius=18)
            p.box(64, 290, max(36, 1152 * f.progress.percent / 100), 36, E.YELLOW, radius=18)
            p.text(f"{f.progress.percent} %", 64, 350, 42, E.TEXT, bold=True)
            p.text(f.progress.text, 1216, 354, 34, E.TEXT_SOFT, anchor="topright")
            p.box(64, 450, 1152, 90, E.YELLOW, radius=14, border=4, border_color=E.TEXT)
            p.text(CANCEL_SYNC, 640, 495, 38, E.ON_YELLOW, bold=True, anchor="center")
        elif f.busy_text:
            p.spinner(112, 250, 40, 7, self.t)
            p.text(f.busy_text, 186, 250, 42, E.TEXT, anchor="midleft")
        elif f.state == "message":
            p.text_block(f.message, 64, 200, 1152, 38, E.TEXT_SOFT, line_h=1.35)
        else:
            p.text("He encontrado estos. El primero es el que mejor encaja.", 64, 150, 32, E.TEXT_SOFT)
            y = 210
            for i, r in enumerate(f.results):
                bg, fg, ring = button_colours(i == f.focus)
                p.box(64, y, 1152, 90, bg, radius=14, border=4 if ring else 0, border_color=ring)
                p.text(r["name"], 94, y + 45, 38, fg, bold=True, anchor="midleft")
                w = p.text_width(r["note"], 28)
                p.text(r["note"], 1186 - w, y + 45, 28, fg, anchor="midleft")
                y += 90 + 16

    def _draw_question(self, p):
        p.text("Ya están bajados", 640, 70, 38, E.TEXT_SOFT, anchor="midtop")
        p.text(ASK_TITLE, 640, 124, 60, E.TEXT, bold=True, anchor="midtop")
        for i, line in enumerate(ASK_LINES):
            p.text(line, 640, 238 + i * 50, 36, E.TEXT_SOFT, anchor="midtop")
        for i, (label, note) in enumerate(ASK_CHOICES):
            x = 150 + i * 510
            bg, fg, ring = button_colours(i == self.flow.ask_focus)
            p.box(x, 420, 470, 140, bg, radius=16, border=4 if ring else 0, border_color=ring)
            p.text(label, x + 235, 470, 42, fg, bold=True, anchor="center")
            p.text(note, x + 235, 522, 28, fg, anchor="center")
