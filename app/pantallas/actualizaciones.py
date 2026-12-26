"""'Actualizaciones': is there a new version, install it now, or choose when it does it
by itself. The work is in app/actualizar.py."""

import time
from datetime import datetime

import pygame

from .. import estilo as E
from .. import teclas as T
from ..actualizar import DAYS
from .base import Screen, button_colours

READ_S = 4          # time to read "Actualizando…" before the picture freezes


def draw_chip(p, right, top, focused):
    """Pill 'Versión nueva', left of the internet one. Returns its left edge."""
    label, size, h = "Versión nueva", 28, 58
    w = p.text_width(label, size, True) + 44
    x = right - w
    bg, fg, ring = (E.YELLOW, E.ON_YELLOW, E.TEXT) if focused else (None, E.YELLOW, E.YELLOW)
    p.box(x, top, w, h, bg, radius=h / 2, border=4, border_color=ring)
    p.text(label, x + 22, top + h / 2, size, fg, bold=True, anchor="midleft")
    return x


class Actualizaciones(Screen):
    def __init__(self, app, back_to):
        super().__init__(app)
        self.back_to = back_to
        self.focus = 0

    quiet = True

    def rows(self):
        auto = self.app.settings["update_auto"]
        return ["now", "auto"] + (["day", "hour"] if auto else []) + ["back"]

    @property
    def help_parts(self):
        if self.rows()[self.focus] in ("auto", "day", "hour"):
            return [("Izquierda y derecha", "cambiar"), ("Atrás", "volver")]
        return [("Flechas", "elegir"), ("OK", "aceptar"), ("Atrás", "volver")]

    def on_action(self, a):
        rows = self.rows()
        row = rows[self.focus]
        if a == T.BACK or (a == T.OK and row == "back"):
            self.app.go(self.back_to)
        elif a == T.UP:
            self.focus = max(0, self.focus - 1)
        elif a == T.DOWN:
            self.focus = min(len(rows) - 1, self.focus + 1)
        elif row == "now":
            if a == T.OK:
                self._now()
        elif row != "back":
            self._change(row, -1 if a == T.LEFT else 1)
        self.app.dirty = True

    def _now(self):
        up = self.app.updater
        if up.ready or up.available or up.doing == "installing":
            up.check(install=True)
            self.app.go(Actualizando(self.app, self))
        else:
            up.check()

    def _change(self, row, step):
        s, up = self.app.settings, self.app.updater
        if row == "auto":
            up.set_schedule(update_auto=not s["update_auto"])
        elif row == "day":
            up.set_schedule(update_day=(s["update_day"] + step) % len(DAYS))
        else:
            up.set_schedule(update_hour=(s["update_hour"] + step) % 24)

    def state_text(self):
        up = self.app.updater
        if not up.enabled:
            return "Aquí no se puede actualizar solo."
        if up.doing:
            return "Buscando…" if up.doing == "checking" else "Bajando la versión nueva…"
        if up.ready:
            return f"La versión {up.ready} ya está preparada."
        if up.available:
            return f"Hay una versión nueva: la {up.available}."
        if up.error:
            return up.error
        if not self.app.net_monitor.status["online"]:
            return "Ahora no hay internet para buscar versiones nuevas."
        if up.latest in up.bad:
            return f"La versión {up.latest} no funcionó, así que sigues con la de antes."
        if up.latest:
            return "Es la última."
        return ""

    def draw(self, p):
        up, s = self.app.updater, self.app.settings
        p.text("Actualizaciones", 64, 44, 54, E.TEXT, bold=True)
        p.text(f"Tienes la versión {up.running}. {self.state_text()}", 64, 124, 32, E.TEXT_SOFT)
        new = up.ready or up.available
        labels = {"now": ("Actualizar ahora" if new else "Buscar ahora", ""),
                  "auto": ("Cuándo", "Solo, a su hora" if s["update_auto"] else "Cuando yo lo pida"),
                  "day": ("Día", DAYS[s["update_day"]]),
                  "hour": ("Hora", f"{s['update_hour']}:00"),
                  "back": ("Volver", "")}
        y = 184
        for i, row in enumerate(self.rows()):
            label, value = labels[row]
            bg, fg, ring = button_colours(i == self.focus)
            p.box(64, y, 1152, 70, bg, radius=14, border=4 if ring else 0, border_color=ring)
            p.text(label, 94, y + 35, 34, fg, bold=True, anchor="midleft")
            if value:
                p.text(value, 940, y + 35, 34, fg, bold=True, anchor="center")
                for x, way in ((715, -1), (1165, 1)):
                    pygame.draw.polygon(p.surf, fg, [p.pt(x - 9 * way, y + 20), p.pt(x - 9 * way, y + 50),
                                                     p.pt(x + 11 * way, y + 35)])
            y += 82
        if s["update_auto"]:
            note = (f"Ahora son las {datetime.now():%H:%M}. Si a su hora está apagado, "
                    "lo hace la próxima vez que lo enciendas.")
        else:
            note = "Cuando haya una versión nueva, te aviso en la lista de películas."
        p.text(note, 64, y + 2, 28, E.TEXT_SOFT)


class Actualizando(Screen):
    """Waits for the new version to be ready and starts it."""
    keeps_screen = True
    animated = True

    def __init__(self, app, back_to):
        super().__init__(app)
        self.back_to = back_to
        self.t = 0.0
        self.at = None

    def on_action(self, a):
        if a == T.BACK and self.app.updater.doing:     # it goes on in the background
            self.app.go(self.back_to)

    def update(self, dt):
        self.t += dt
        up = self.app.updater
        if up.doing:
            return
        if up.ready:
            if self.at is None:
                self.at = time.monotonic() + READ_S
            elif time.monotonic() > self.at:
                self.app.restart()
            return
        self.app.go(self.back_to)
        self.app.notice("No se ha podido actualizar" if up.error else "Ya tienes la última versión")

    def draw(self, p):
        p.spinner(640, 220, 70, 10, self.t)
        p.text("Actualizando…", 640, 330, 68, E.TEXT, bold=True, anchor="midtop")
        p.text_block("No lo desenchufes, por favor. Las películas vuelven solas en un momento.",
                     190, 440, 900, 38, E.TEXT_SOFT, line_h=1.35, align="center")
