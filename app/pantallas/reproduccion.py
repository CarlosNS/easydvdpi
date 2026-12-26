"""While a film plays. Everything here is drawn by mpv on top of the video (osd.py).

No menu:  OK or arrows open the menu bar, Atrás opens it on "Salir" (one stray press
          must not throw papá out of the film), Play/Pausa pauses.
Menu bar: Pausa/Seguir · Tamaño de letra · Ajustar subtítulos · Buscar subtítulos · Salir.
Timeline: above the buttons (Up), or straight away with Left / Right during the film.
          Left and Right move the film 30 s; many presses in a row, faster.
Size:     same choices as the Tamaño screen, applied live to the real subtitles.
Adjust:   'Antes' / 'Después' a tenth of a second at a time (remembered per film), or
          'Sincronizar solo', which listens to the film and fits the subtitles."""

import time

from .. import estilo as E
from .. import osd
from .. import sincro
from .. import teclas as T
from ..progreso import film_key
from ..subtitulos import Job
from .base import Screen
from .buscar import ASK_CHOICES, ASK_LINES, ASK_TITLE, CANCEL_SYNC, SearchFlow

MENU = ["pause", "size", "adjust", "search", "exit"]
ADJUST = ["earlier", "auto", "later"]
STEP_S = 0.1
SEEK_WAIT_S = 0.4         # the film jumps once the keys rest, not on every press
SEEK_RUN_S = 0.9          # presses closer than this count as "in a row"


def seek_step(run):
    """Seconds to move for the n-th press in a row (1, 2, 3…)."""
    return 30 if run <= 6 else (60 if run <= 16 else 300)
MENU_HIDE_S = 10          # the bar hides itself after this long without keys
NOTICE_S = 2.8
SAMPLE = "Así se verán los subtítulos."
SUB_MARGIN_NORMAL, SUB_MARGIN_MENU = 22, 240


def clock(seconds):
    s = int(seconds or 0)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def look(focused):
    return (E.YELLOW, E.ON_YELLOW, E.TEXT) if focused else (E.BUTTON, E.TEXT, None)


class Reproduccion(Screen):
    is_playback = True
    animated = True

    def __init__(self, app, movie, back_to):
        super().__init__(app)
        self.movie = movie
        self.back_to = back_to
        self.t = 0.0
        self.mode = None           # None, "menu" or "size"
        self.focus = 0
        self.last_key = 0.0
        self.notice = ""
        self.notice_until = 0.0
        self.size_row = 0
        self.size = app.settings["sub_size"]
        self.background = app.settings["sub_background"]
        self.was_paused = False
        self._drawn = None
        self.search = None
        self._last_save = time.monotonic()
        self._told_no_subs = False
        self.adjust_focus = 1
        self.delay = app.delays.get(film_key(movie))
        self.sync_job = None
        self.sync_note = ""
        self.sync_progress = None
        self.on_bar = False        # the timeline has the focus, not the buttons
        self.seek_target = None    # where the film is about to jump
        self.seek_run = 0
        self.seek_key = 0.0

    # --- keys -------------------------------------------------------------------
    def on_action(self, a):
        p = self.app.player
        self.last_key = time.monotonic()
        if a == T.PLAYPAUSE and self.mode not in ("size", "search") and not self.sync_job:
            p.toggle_pause()
            p.paused = not p.paused
        elif self.mode is None:
            self.mode, self.focus = "menu", (len(self.menu()) - 1 if a == T.BACK else 0)
            self.on_bar = a in (T.LEFT, T.RIGHT)
            p.set_property("sub-margin-y", SUB_MARGIN_MENU)
        elif self.mode == "menu":
            self._menu_key(a)
        elif self.mode == "size":
            self._size_key(a)
        elif self.mode == "search":
            if self.search.on_action(a) == "close":
                self._end_search()
        elif self.mode == "adjust":
            self._adjust_key(a)
        self._refresh(force=True)

    def _menu_key(self, a):
        p = self.app.player
        if self.on_bar and a in (T.LEFT, T.RIGHT):
            self._seek_key(a)
        elif self.on_bar and a in (T.OK, T.BACK):
            self._apply_seek()
            self._close_menu()
        elif a == T.UP:
            self.on_bar = True
        elif a == T.DOWN:
            self.on_bar = False
        elif a == T.LEFT:
            self.focus = max(0, self.focus - 1)
        elif a == T.RIGHT:
            self.focus = min(len(self.menu()) - 1, self.focus + 1)
        elif a == T.BACK:
            self._close_menu()
        elif a == T.OK:
            item = self.menu()[self.focus]
            if item == "audio":
                self.say("Idioma del audio: " + p.next_audio())   # the menu stays, to try the next one
            elif item == "pause":
                p.toggle_pause()
                p.paused = not p.paused
                self._close_menu()
            elif item == "size":
                self.was_paused = p.paused
                p.set_pause(True)               # do not miss the film while choosing
                p.set_property("sub-visibility", False)
                self.size = self.app.settings["sub_size"]
                self.background = self.app.settings["sub_background"]
                self.size_row = 0
                self.mode = "size"
            elif item == "adjust":
                self.adjust_focus = 1
                self.sync_note = ""
                self.mode = "adjust"
                p.set_property("sub-margin-y", SUB_MARGIN_NORMAL)   # watch them move
            elif item == "search":
                self.was_paused = p.paused
                p.set_pause(True)
                self.search = SearchFlow(self.app, self.movie)
                self.mode = "search"
            else:
                self.app.stop_playback()

    def _seek_key(self, a):
        p = self.app.player
        if not p.duration:
            return
        now = time.monotonic()
        self.seek_run = self.seek_run + 1 if now - self.seek_key < SEEK_RUN_S else 1
        self.seek_key = now
        step = seek_step(self.seek_run) * (-1 if a == T.LEFT else 1)
        base = p.position if self.seek_target is None else self.seek_target
        # never past the end: that would close the film
        self.seek_target = max(0.0, min(base + step, max(0.0, p.duration - 10)))

    def _apply_seek(self):
        if self.seek_target is not None:
            self.app.player.seek_to(self.seek_target)
            self.seek_target = None

    def _size_key(self, a):
        p = self.app.player
        if a == T.UP:
            self.size_row = 0
        elif a == T.DOWN:
            self.size_row = 1
        elif a in (T.LEFT, T.RIGHT):
            step = -1 if a == T.LEFT else 1
            if self.size_row == 0:
                self.size = max(0, min(len(E.SUB_SIZES) - 1, self.size + step))
            else:
                self.background = a == T.LEFT
            p.apply_sub_style(self.size, self.background)
        elif a in (T.OK, T.BACK):
            s = self.app.settings
            s["sub_size"], s["sub_background"] = self.size, self.background
            p.apply_sub_style()
            p.set_property("sub-visibility", True)
            p.set_pause(self.was_paused)
            self._close_menu()
            self.say("Letra: " + E.SUB_SIZES[self.size][0])

    def _adjust_key(self, a):
        p = self.app.player
        if self.sync_job:                            # listening: slow with a disc
            if a in (T.OK, T.BACK):
                self._cancel_sync()
            return
        if a == T.LEFT:
            self.adjust_focus = max(0, self.adjust_focus - 1)
        elif a == T.RIGHT:
            self.adjust_focus = min(len(ADJUST) - 1, self.adjust_focus + 1)
        elif a in (T.BACK, T.UP):
            self._close_menu()
        elif a == T.OK:
            what = ADJUST[self.adjust_focus]
            if what == "auto":
                self._start_sync()
            else:
                # mpv's sub-delay: negative shows the lines earlier
                self.delay += -STEP_S if what == "earlier" else STEP_S
                p.set_property("sub-delay", self.delay)
                self.app.delays.set(film_key(self.movie), self.delay)
                self.sync_note = ""

    def _start_sync(self):
        if not sincro.available():
            self.sync_note = "Aquí no está instalado el ajuste automático. Usa Antes y Después."
            return
        p = self.app.player
        video = self.movie.parts[min(p.part, len(self.movie.parts) - 1)]

        def got(track):
            if not track:
                self.sync_note = "Ahora no hay subtítulos puestos."
                self._refresh(force=True)
                return
            self.was_paused = p.paused
            p.set_pause(True)            # no stutter while it listens
            self.sync_note = ""
            self.sync_progress = sincro.Progress()
            self.sync_job = Job(sincro.sync_track, video, track, self.sync_progress)
            self._refresh(force=True)
        p.get_property("current-tracks/sub", got)

    def _cancel_sync(self):
        self.sync_job = None
        self.sync_progress.cancel()
        self.app.player.set_pause(self.was_paused)
        self.sync_note = "Cancelado. Los subtítulos siguen como estaban."

    def on_leave(self):
        """Nothing goes on reading the disc once the film is closed."""
        if self.sync_job:
            self.sync_progress.cancel()
        if self.search:
            self.search.cancel_sync()

    def _sync_done(self):
        job, self.sync_job = self.sync_job, None
        p = self.app.player
        p.set_pause(self.was_paused)
        if job.error:
            self.sync_note = ("Estos subtítulos son imágenes y no se pueden ajustar solos. "
                              "Usa Antes y Después." if isinstance(job.error, ValueError) else
                              "No he podido ajustarlos solo. Usa Antes y Después.")
            return
        path = job.result["path"]
        self.app.sub_memory.set(self.movie, path)
        self.movie.chosen_sub = path
        if path not in self.movie.subtitle_files:
            self.movie.subtitle_files.append(path)
        self.delay = 0.0
        p.set_property("sub-delay", 0.0)
        self.app.delays.set(film_key(self.movie), 0.0)
        p.add_subtitle(path)
        self._close_menu()
        self.say("Subtítulos ajustados")

    def delay_text(self):
        if abs(self.delay) < 0.01:
            return "Ahora están como venían."
        n = f"{abs(self.delay):.1f}".replace(".", ",").replace(",0", "")
        return f"Ahora salen {n} s {'antes' if self.delay < 0 else 'después'}."

    def save_progress(self):
        p = self.app.player
        self._last_save = time.monotonic()
        if p.position > 0:
            self.app.progress.record(self.movie, p.part, p.position, p.duration)

    def _end_search(self, path=None, text="Subtítulos puestos"):
        p = self.app.player
        if path:
            p.add_subtitle(path)
        p.set_pause(self.was_paused)
        self.search = None
        self._close_menu()
        if path:
            self.say(text)

    def menu(self):
        """'Idioma' only shows in films that have more than one audio track."""
        return MENU[:1] + ["audio"] + MENU[1:] if self.app.player.audio_tracks else MENU

    def _close_menu(self):
        self.mode = None
        self.on_bar = False
        self.app.player.set_property("sub-margin-y", SUB_MARGIN_NORMAL)

    def say(self, text):
        self.notice = text
        self.notice_until = time.monotonic() + NOTICE_S

    # --- loop -------------------------------------------------------------------
    def update(self, dt):
        self.t += dt
        now = time.monotonic()
        p = self.app.player
        if now - self._last_save > 15 and p.position > 0:
            self.save_progress()
        if self.seek_target is not None and now - self.seek_key > SEEK_WAIT_S:
            self._apply_seek()
        if self.sync_job and self.sync_job.done:
            self._sync_done()
        if self.mode == "menu" and now - self.last_key > MENU_HIDE_S:
            self._close_menu()
        if self.mode == "search":
            self.search.update()
            if self.search.finished:
                self._end_search(self.search.finished, self.search.done_text)
        if self.notice and now > self.notice_until:
            self.notice = ""
        if p.has_spanish_subs is False and not self._told_no_subs:
            self._told_no_subs = True
            if not p.paused:
                self.say("Esta película no trae subtítulos en español")
        self._refresh()

    def _refresh(self, force=False):
        """Send the overlay to mpv only when what it shows has changed."""
        p = self.app.player
        ass = self.build()
        if force or ass != self._drawn:
            p.overlay(ass or None)
            self._drawn = ass

    # --- drawing ------------------------------------------------------------------
    def build(self):
        p = self.app.player
        sc = osd.Scene()
        if self.mode == "size":
            self._draw_size(sc)
        elif self.mode == "search":
            self._draw_search(sc)
        elif self.mode == "adjust":
            self._draw_adjust(sc)
        else:
            if p.paused:
                self._draw_pause(sc)
            if self.mode == "menu":
                self._draw_menu(sc)
        if self.notice:
            w = osd.text_width(self.notice, 34) + 68
            h = 34 * 1.2 + 40
            sc.box(1240 - w, 34, w, h, E.YELLOW, radius=16)
            sc.text(self.notice, 1240 - w / 2, 34 + h / 2, 34, E.ON_YELLOW, True, anchor=5)
        return sc.ass()

    def _draw_pause(self, sc):
        """Big sign in the middle; it also fits above the menu bar."""
        sc.circle(640, 360, 122, E.TEXT)
        sc.circle(640, 360, 114, E.BG)
        for x in (640 - 54, 640 + 16):
            sc.box(x, 360 - 58, 38, 116, E.YELLOW, radius=8)

    def _draw_menu(self, sc):
        p = self.app.player
        top = 720 - 204
        sc.box(0, top, 1280, 204, (8, 10, 14), 0.92)
        y = top + 26 + 18
        title = "Mover la película" if self.on_bar else self.movie.title
        pos = p.position if self.seek_target is None else self.seek_target
        tw = min(osd.text_width(title, 30), 420)
        sc.text(title, 48, y, 30, E.TEXT, True, anchor=4)
        time_txt = f"{clock(pos)} de {clock(p.duration)}"
        timew = osd.text_width(time_txt, 30, False)
        sc.text(time_txt, 1232, y, 30, E.YELLOW if self.on_bar else E.TEXT, False, anchor=6)
        bx, bw = 48 + tw + 24, 1232 - timew - 24 - (48 + tw + 24)
        sc.box(bx, y - 7, bw, 14, (0x3A, 0x43, 0x52), radius=7)
        frac = min(pos / p.duration, 1) if p.duration else 0
        if frac > 0:
            sc.box(bx, y - 7, max(14, bw * frac), 14, E.YELLOW, radius=7)
        if self.on_bar:
            sc.box(bx + bw * frac - 20, y - 20, 40, 40, E.YELLOW, radius=20, border=4,
                   border_rgb=E.TEXT)
        names = {"pause": ["Seguir" if p.paused else "Pausa"], "audio": ["Idioma audio", p.audio_name()],
                 "size": ["Tamaño", "de letra"], "adjust": ["Ajustar", "subtítulos"],
                 "search": ["Buscar", "subtítulos"], "exit": ["Salir"]}
        labels = [names[item] for item in self.menu()]
        n = len(labels)
        # short words ("Pausa", "Salir") give room to "Idioma audio"
        weights = [{"pause": 0.8, "exit": 0.8, "audio": 1.4}.get(m, 1) for m in self.menu()]
        unit = (1280 - 96 - (n - 1) * 18) / sum(weights)
        by = top + 26 + 36 + 20
        x = 48
        for i, lines in enumerate(labels):
            bg, fg, ring = look(i == self.focus and not self.on_bar)
            col_w = unit * weights[i]
            sc.box(x, by, col_w, 92, bg, radius=14, border=4 if ring else 0, border_rgb=ring)
            line_h = 30 * 1.15
            y0 = by + 46 - line_h * (len(lines) - 1) / 2
            for j, line in enumerate(lines):
                sc.text(line, x + col_w / 2, y0 + j * line_h, 30, fg, True, anchor=5)
            x += col_w + 18

    def _draw_size(self, sc):
        sc.box(0, 0, 1280, 356, (8, 10, 14), 0.94)
        sc.text("Tamaño de la letra de los subtítulos", 48, 30, 46, E.TEXT, True)
        col_w = (1280 - 96 - 3 * 16) / 4
        for i, (name, _) in enumerate(E.SUB_SIZES):
            on = i == self.size
            bg, fg, _r = look(on)
            ring = E.TEXT if on and self.size_row == 0 else None
            x = 48 + i * (col_w + 16)
            sc.box(x, 106, col_w, 150, bg, radius=14, border=4 if ring else 0, border_rgb=ring)
            sample = 30 + i * 14
            block = sample + 6 + 26 * 1.2
            sc.text("Aa", x + col_w / 2, 106 + 75 - block / 2, sample, fg, True, anchor=8)
            sc.text(name, x + col_w / 2, 106 + 75 + block / 2, 26, fg, True, anchor=2)
        y = 276
        label = "Fondo oscuro detrás del texto:"
        sc.text(label, 48, y + 28, 30, E.TEXT, False, anchor=4)
        x = 48 + osd.text_width(label, 30, False) + 24
        for text, value in (("Sí", True), ("No", False)):
            on = value == self.background
            bg, fg, _r = look(on)
            ring = E.TEXT if on and self.size_row == 1 else None
            bw = osd.text_width(text, 30) + 68
            sc.box(x, y, bw, 56, bg, radius=12, border=4 if ring else 0, border_rgb=ring)
            sc.text(text, x + bw / 2, y + 28, 30, fg, True, anchor=5)
            x += bw + 16
        # preview line, drawn like the subtitles will look
        size = E.SUB_SIZES[self.size][1]
        if self.background:
            w = osd.text_width(SAMPLE, size) + 44
            h = size * 1.25 + 12
            sc.box(640 - w / 2, 624 - h, w, h, (0, 0, 0), 0.78, radius=8)
        sc.text(SAMPLE, 640, 624 - 6, size, E.TEXT, True, anchor=2, outline=2)

    def _draw_adjust(self, sc):
        sc.box(0, 0, 1280, 330, (8, 10, 14), 0.94)
        sc.text("Ajustar los subtítulos", 48, 30, 46, E.TEXT, True)
        sc.text("Si las frases salen antes o después de que hablen.", 48, 96, 30, E.TEXT_SOFT, False)
        step = f"{STEP_S:.1f}".replace(".", ",")
        labels = [f"Antes ({step} s)", "Sincronizar solo", f"Después ({step} s)"]
        col_w = (1280 - 96 - 2 * 18) / 3
        if self.sync_job:
            sc.box(48, 150, 420, 92, E.YELLOW, radius=14, border=4, border_rgb=E.TEXT)
            sc.text("Cancelar", 258, 196, 36, E.ON_YELLOW, True, anchor=5)
            sc.text("Pulsa OK para dejarlo.", 490, 196, 30, E.TEXT_SOFT, False, anchor=4)
            labels = []
        for i, label in enumerate(labels):
            on = i == self.adjust_focus
            bg, fg, ring = look(on)
            x = 48 + i * (col_w + 18)
            sc.box(x, 150, col_w, 92, bg, radius=14, border=4 if ring else 0, border_rgb=ring)
            sc.text(label, x + col_w / 2, 196, 32, fg, True, anchor=5)
        if self.sync_job:
            g = self.sync_progress
            sc.box(48, 270, 420, 32, E.BUTTON, radius=16)
            sc.box(48, 270, max(32, 420 * g.percent / 100), 32, E.YELLOW, radius=16)
            sc.text(f"{g.percent} %", 490, 286, 32, E.TEXT, True, anchor=4)
            sc.text(g.text, 1232, 286, 30, E.TEXT, False, anchor=6)
            return
        note = self.sync_note or self.delay_text()
        sc.text(note, 48, 286, 30, E.TEXT, False, anchor=4)

    def _draw_search(self, sc):
        f = self.search
        sc.box(0, 0, 1280, 720, (14, 17, 22), 0.96)
        if f.state == "asking":
            sc.text("Ya están bajados", 640, 70, 38, E.TEXT_SOFT, False, anchor=8)
            sc.text(ASK_TITLE, 640, 124, 60, E.TEXT, True, anchor=8)
            for i, line in enumerate(ASK_LINES):
                sc.text(line, 640, 238 + i * 50, 36, E.TEXT_SOFT, False, anchor=8)
            for i, (label, note) in enumerate(ASK_CHOICES):
                x = 150 + i * 510
                bg, fg, ring = look(i == f.ask_focus)
                sc.box(x, 420, 470, 140, bg, radius=16, border=4 if ring else 0, border_rgb=ring)
                sc.text(label, x + 235, 470, 42, fg, True, anchor=5)
                sc.text(note, x + 235, 522, 28, fg, False, anchor=5)
            return
        sc.text(f"Subtítulos para «{f.movie.title}»", 64, 48, 54, E.TEXT, True)
        if f.state == "syncing":
            sc.text(f.busy_text, 64, 210, 42, E.TEXT, False)
            sc.box(64, 290, 1152, 36, E.BUTTON, radius=18)
            sc.box(64, 290, max(36, 1152 * f.progress.percent / 100), 36, E.YELLOW, radius=18)
            sc.text(f"{f.progress.percent} %", 64, 350, 42, E.TEXT, True)
            sc.text(f.progress.text, 1216, 354, 34, E.TEXT_SOFT, False, anchor=9)
            sc.box(64, 450, 1152, 90, E.YELLOW, radius=14, border=4, border_rgb=E.TEXT)
            sc.text(CANCEL_SYNC, 640, 495, 38, E.ON_YELLOW, True, anchor=5)
        elif f.busy_text:
            dots = "." * (1 + int(self.t * 2) % 3)
            sc.text(f.busy_text.rstrip("…") + dots, 64, 250, 42, E.TEXT, False, anchor=4)
        elif f.state == "message":
            sc.text(f.message, 64, 200, 38, E.TEXT_SOFT, False)
            sc.text("Pulsa OK para volver a la película.", 64, 270, 32, E.TEXT_SOFT, False)
        else:
            sc.text("He encontrado estos. El primero es el que mejor encaja.", 64, 150, 32,
                    E.TEXT_SOFT, False)
            y = 210
            for i, r in enumerate(f.results):
                bg, fg, ring = look(i == f.focus)
                sc.box(64, y, 1152, 90, bg, radius=14, border=4 if ring else 0, border_rgb=ring)
                sc.text(r["name"], 94, y + 45, 38, fg, True, anchor=4)
                sc.text(r["note"], 1186, y + 45, 28, fg, False, anchor=6)
                y += 106

    def draw(self, p):
        # Seen only for a moment (or on a PC without mpv picture yet)
        p.spinner(640, 300, 48, 8, self.t)
        p.text("Cargando la película…", 640, 390, 52, E.TEXT, bold=True, anchor="midtop")
        p.text(self.movie.title, 640, 470, 34, E.TEXT_SOFT, anchor="midtop")
