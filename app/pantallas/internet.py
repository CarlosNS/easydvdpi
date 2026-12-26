"""'Conectar a internet': menu, phone (QR codes), remote (network list + on-screen
keyboard), USB stick instructions, and the connecting / result screens.

Films never need internet (only covers and subtitle search do), so none of this
blocks anything: it is reached from the small indicator at the top right."""

import time

import pygame

from .. import estilo as E
from .. import red
from .. import teclas as T
from ..subtitulos import Job
from .base import Screen, button_colours

WIFI_ICON_GREY = (154, 163, 175)


# ---------------------------------------------------------------- indicator
PHASES = {"searching": "Buscando internet…", "joining": "Conectando a internet…"}


def chip_label(status, hint=False):
    if status["online"]:
        return "Con internet (cable)" if status["via"] == "cable" else "Con internet"
    if status.get("phase"):
        return PHASES[status["phase"]]
    return "Sin internet: pulsa OK" if hint else "Sin internet"


def draw_bars(p, x, y, h, level, colour, dim=0.3):
    """Signal bars icon, bottom-left at (x, y+h). level 0 = no connection."""
    w, gap = h * 0.2, h * 0.12
    for i in range(4):
        bh = h * (i + 1) / 4
        on = i < level
        c = colour if on else tuple(int(v * dim + 14 * (1 - dim)) for v in colour[:3])
        p.box(x + i * (w + gap), y + h - bh, w, bh, c, radius=w * 0.25)
    return 4 * w + 3 * gap


def draw_chip(p, status, right, top, focused, hint=False):
    """Pill at the top right: 'Sin internet' (yellow); 'Con internet' or still looking (quiet)."""
    label = chip_label(status, hint)
    size = 28
    tw = p.text_width(label, size, True)
    w, h = tw + 34 + 12 + 44, 58
    x = right - w
    online, phase = status["online"], status.get("phase")
    if focused:
        bg, fg, ring = E.YELLOW, E.ON_YELLOW, E.TEXT
    elif online:
        bg, fg, ring = None, E.TEXT_MUTED, (42, 50, 64)
    elif phase:
        bg, fg, ring = None, E.TEXT_SOFT, (42, 50, 64)
    else:
        bg, fg, ring = None, E.YELLOW, E.YELLOW
    p.box(x, top, w, h, bg, radius=h / 2, border=4, border_color=ring)
    draw_bars(p, x + 22, top + 15, 28, 4 if online else (2 if phase == "joining" else 0), fg, dim=0.45)
    p.text(label, x + 22 + 34 + 12, top + h / 2, size, fg, bold=True, anchor="midleft")
    return x


# ---------------------------------------------------------------- shared bits
class _Base(Screen):
    ok_help = "aceptar"

    def __init__(self, app, back_to):
        super().__init__(app)
        self.back_to = back_to          # where 'Volver' finally goes (list, Enchufa…)

    @property
    def status(self):
        return self.app.net_monitor.status

    def title(self, p, txt, y=48, size=54):
        return p.text_block(txt, 64, y, 1152, size, E.TEXT, bold=True, line_h=1.12, max_lines=2)

    def buttons(self, p, items, focus, y, h=74, gap=14):
        for i, (label, note) in enumerate(items):
            bg, fg, ring = button_colours(i == focus)
            p.box(64, y, 1152, h, bg, radius=14, border=4 if ring else 0, border_color=ring)
            p.text(label, 94, y + h / 2, 34, fg, bold=True, anchor="midleft")
            if note:
                w = p.text_width(note, 26)
                p.text(note, 1186 - w, y + h / 2, 26, fg, anchor="midleft")
            y += h + gap
        return y


# ---------------------------------------------------------------- menu
MENU = [("phone", "Con el móvil", "Lo más fácil"),
        ("remote", "Con el mando", "Teclado en la tele"),
        ("usb", "Con un pendrive", "Archivo wifi.txt"),
        ("update", "Actualizaciones", ""),
        ("back", "Volver", "")]


class Internet(_Base):
    def __init__(self, app, back_to, focus=0):
        super().__init__(app, back_to)
        self.focus = focus
        self.saved = []
        self._saved_job = Job(app.net.saved)

    def update(self, dt):
        if self._saved_job and self._saved_job.done:
            self.saved = self._saved_job.result or []
            self._saved_job = None
            self.app.dirty = True

    def on_action(self, a):
        if a == T.UP and self.focus > 0:
            self.focus -= 1
        elif a == T.DOWN and self.focus < len(MENU) - 1:
            self.focus += 1
        elif a == T.BACK:
            self.app.go(self.back_to)
            return
        elif a == T.OK:
            what = MENU[self.focus][0]
            if what == "phone":
                self.app.go(Movil(self.app, self.back_to))
            elif what == "remote":
                self.app.go(Redes(self.app, self.back_to))
            elif what == "usb":
                self.app.go(Pendrive(self.app, self.back_to))
            elif what == "update":
                from .actualizaciones import Actualizaciones
                self.app.go(Actualizaciones(self.app, Internet(self.app, self.back_to, self.focus)))
            else:
                self.app.go(self.back_to)
            return
        else:
            return
        self.app.dirty = True

    def draw(self, p):
        y = 48 + self.title(p, "Conectar a internet")
        st = self.status
        if st["via"] == "cable":
            now = "Ahora hay internet por el cable, así que no hace falta wifi."
        elif st["online"]:
            now = f"Ahora hay internet por wifi ({st['ssid']})." if st.get("ssid") else "Ahora hay internet."
        elif st.get("phase"):
            now = PHASES[st["phase"]] + " Espera un momento."
        else:
            now = "Ahora mismo no hay internet."
        text = now + " Las películas funcionan igual sin internet; solo hace falta para las portadas" \
                     " y para buscar subtítulos."
        y += 20 + p.text_block(text, 64, y + 20, 1152, 30, E.TEXT_SOFT, line_h=1.35, max_lines=3)
        notes = {"update": f"Versión nueva: la {self.app.updater.available}"
                 if self.app.updater.available else ""}
        y = self.buttons(p, [(m[1], notes.get(m[0], m[2])) for m in MENU], self.focus, y + 16,
                         h=60, gap=10)
        if self.saved:
            names = ", ".join(self.saved[:4]) + ("…" if len(self.saved) > 4 else "")
            p.text_block(f"Redes guardadas, que se usan solas: {names}.", 64, y + 2, 1152, 24,
                         E.TEXT_MUTED, max_lines=1)


# ---------------------------------------------------------------- remote: networks
class Redes(_Base):
    ok_help = "elegir"
    VISIBLE = 5

    def __init__(self, app, back_to):
        super().__init__(app, back_to)
        self.focus = 0
        self.first = 0
        self.networks = None
        self.t = 0.0
        self.job = Job(app.net.scan)

    @property
    def animated(self):
        return self.networks is None

    def update(self, dt):
        self.t += dt
        if self.job and self.job.done:
            self.networks = self.job.result or []
            self.job = None
            self.app.dirty = True

    def on_action(self, a):
        if a == T.BACK:
            self.app.go(Internet(self.app, self.back_to, focus=1))
            return
        if not self.networks:
            return
        n = len(self.networks)
        if a == T.UP and self.focus > 0:
            self.focus -= 1
        elif a == T.DOWN and self.focus < n - 1:
            self.focus += 1
        elif a == T.OK:
            net = self.networks[self.focus]
            if net["saved"] or not net["secure"]:
                self.app.go(Conectando(self.app, self.back_to, net["ssid"], None, "mando",
                                       retry=lambda: Redes(self.app, self.back_to)))
            else:
                self.app.go(Teclado(self.app, self.back_to, net["ssid"]))
            return
        else:
            return
        if self.focus < self.first:
            self.first = self.focus
        elif self.focus >= self.first + self.VISIBLE:
            self.first = self.focus - self.VISIBLE + 1
        self.app.dirty = True

    def draw(self, p):
        y = 48 + self.title(p, "Elige tu wifi")
        if self.networks is None:
            p.spinner(112, y + 90, 40, 7, self.t)
            p.text("Buscando redes…", 186, y + 90, 42, E.TEXT, anchor="midleft")
            return
        if not self.networks:
            p.text_block("No veo ninguna red wifi. Acerca el reproductor al router o prueba con un "
                         "cable.", 64, y + 30, 1152, 34, E.TEXT_SOFT, line_h=1.35)
            return
        p.text("Estas son las redes que veo. La de más arriba es la que mejor llega.", 64, y + 18,
               30, E.TEXT_SOFT)
        y += 18 + 36 + 22
        for i in range(self.first, min(len(self.networks), self.first + self.VISIBLE)):
            net = self.networks[i]
            bg, fg, ring = button_colours(i == self.focus)
            h = 76
            p.box(64, y, 1152, h, bg, radius=14, border=4 if ring else 0, border_color=ring)
            draw_bars(p, 94, y + 21, 34, red.bars(net["signal"]), fg, dim=0.35)
            note = "Guardada" if net["saved"] else ("Con contraseña" if net["secure"] else "Abierta")
            nw = p.text_width(note, 26)
            p.text_block(net["ssid"], 160, y + (h - 34 * 1.2) / 2, 1186 - nw - 40 - 160, 34, fg,
                         bold=True, max_lines=1)
            p.text(note, 1186 - nw, y + h / 2, 26, fg, anchor="midleft")
            y += h + 14
        # small triangles when the list continues above or below (as in the film list)
        top, bottom = 48 + 54 * 1.12 + 18 + 36 + 22, y - 14
        if self.first > 0:
            triangle(p, 1248, top + 16, up=True)
        if self.first + self.VISIBLE < len(self.networks):
            triangle(p, 1248, bottom - 16, up=False)


# ---------------------------------------------------------------- remote: keyboard
LETTERS = ["1234567890", "qwertyuiop", "asdfghjklñ", "zxcvbnm.-_"]
SYMBOLS = ["1234567890", "!@#$%&*()?", "/+=:;\"'<>,", "€¿¡[]{}~^|"]
SPECIAL = ["shift", "mode", "space", "delete", "connect"]
DOUBLE_S = 0.8            # two presses on MAYÚS this close lock the capitals


class Teclado(_Base):
    ok_help = "escribir"

    def __init__(self, app, back_to, ssid, password=""):
        super().__init__(app, back_to)
        self.ssid = ssid
        self.password = password
        self.row, self.col = 1, 0
        self.shift = False
        self.caps = False           # MAYÚS pressed twice in a row: stays until pressed again
        self._shift_at = -9.0
        self.symbols = False

    def keys(self, r):
        return list((SYMBOLS if self.symbols else LETTERS)[r]) if r < 4 else SPECIAL

    def on_action(self, a):
        r, c = self.row, self.col
        if a == T.BACK:
            self.app.go(Redes(self.app, self.back_to))
            return
        n = len(self.keys(r))
        if a == T.LEFT:                  # past one edge, on to the other one
            c = (c - 1) % n
        elif a == T.RIGHT:
            c = (c + 1) % n
        elif a == T.UP and r > 0:
            if r == 4:
                c = min(9, c * 2)
            r -= 1
        elif a == T.DOWN and r < 4:
            r += 1
            if r == 4:
                c = c // 2
        elif a == T.OK:
            self.press(r, c)
        self.row, self.col = r, c
        self.app.dirty = True

    def press(self, r, c):
        if r < 4:
            ch = self.keys(r)[c]
            self.password += ch.upper() if (self.shift or self.caps) else ch
            self.shift = False
            return
        k = SPECIAL[c]
        if k == "shift":
            now = time.monotonic()
            if self.caps:
                self.caps = self.shift = False
            elif self.shift and now - self._shift_at < DOUBLE_S:
                self.caps, self.shift = True, False
            else:
                self.shift = not self.shift
            self._shift_at = now
        elif k == "mode":
            self.symbols = not self.symbols
        elif k == "space":
            self.password += " "
        elif k == "delete":
            self.password = self.password[:-1]
        elif k == "connect":
            if not self.password:
                self.app.notice("Escribe primero la contraseña")
                return
            ssid, pw = self.ssid, self.password
            self.app.go(Conectando(self.app, self.back_to, ssid, pw, "mando",
                                   retry=lambda: Teclado(self.app, self.back_to, ssid, pw)))

    def draw(self, p):
        p.text_block(f"Contraseña de «{self.ssid}»", 64, 30, 1152, 44, E.TEXT, bold=True,
                     max_lines=1)
        # the password is shown while typing, so mistakes are easy to see
        fx, fy, fw, fh = 64, 101, 900, 72
        p.box(fx, fy, fw, fh, E.TEXT, radius=12)
        shown = self.password
        while shown and p.text_width(shown, 40, True) > fw - 60:
            shown = shown[1:]
        tw = p.text_width(shown, 40, True)
        p.text(shown, fx + 24, fy + fh / 2, 40, E.ON_YELLOW, bold=True, anchor="midleft")
        p.box(fx + 24 + tw + 4, fy + 14, 4, fh - 28, E.ON_YELLOW)
        p.text_block("Se ve mientras la escribes", 984, fy + 8, 232, 24, E.TEXT_SOFT,
                     line_h=1.2, max_lines=2)
        y = 191
        key_w = (1152 - 9 * 10) / 10
        for r in range(5):
            x = 64
            for c, k in enumerate(self.keys(r)):
                span = 1 if r < 4 else 2
                w = key_w * span + 10 * (span - 1)
                on = (r, c) == (self.row, self.col)
                bg, fg, ring = button_colours(on)
                if r < 4:
                    label, size = (k.upper() if (self.shift or self.caps) else k), 34
                else:
                    size = 28
                    label = {"shift": "MAYÚS FIJAS" if self.caps else ("MAYÚS ✓" if self.shift else "Mayúsculas"),
                             "mode": "Letras" if self.symbols else "Símbolos",
                             "space": "Espacio", "delete": "Borrar", "connect": "Conectar"}[k]
                    if k == "connect" and not on:
                        bg, fg = E.CARD_FOCUS, E.YELLOW
                p.box(x, y, w, 70, bg, radius=12, border=4 if ring else 0, border_color=ring)
                p.text(label, x + w / 2, y + 35, size, fg, bold=True, anchor="center")
                x += w + 10
            y += 80


# ---------------------------------------------------------------- phone
class Movil(_Base):
    ok_help = "volver"

    def __init__(self, app, back_to):
        super().__init__(app, back_to)
        self.t = 0.0
        self.state = "preparing"
        self.error = ""
        self.page = None
        self.password = None
        self.networks = []
        self.qr_join = self.qr_page = None
        self.app.net_monitor.paused = True
        self.job = Job(self._prepare)

    animated = True

    def _prepare(self):
        net = self.app.net
        # scan first: while the phone network is up the wifi chip cannot look around
        self.networks = net.scan()
        password = net.hotspot_start()
        host = red.HOTSPOT_IP if isinstance(net, red.NmNet) else "127.0.0.1"
        self.page = red_page(self.networks, host)
        return password, host

    def update(self, dt):
        self.t += dt
        if self.job and self.job.done:
            job, self.job = self.job, None
            if job.error:
                self.state = "error"
                self.error = ("No he podido crear la red para el móvil. Prueba con el mando o con "
                              "un pendrive.")
                self._cleanup()
            else:
                self.password, host = job.result
                self.qr_join = qr_matrix(red.wifi_qr_text(red.HOTSPOT_SSID, self.password))
                port = self.page.port
                self.url = f"http://{host}/" if port == 80 else f"http://{host}:{port}/"
                self.qr_page = qr_matrix(self.url)
                self.state = "waiting"
            self.app.dirty = True
        if self.page:
            if self.state == "waiting" and self.page.visited:
                self.state = "phone"
                self.app.dirty = True
            got = self.page.pending()
            if got:
                ssid, password = got
                stop = self._stopper()
                self.app.go(Conectando(self.app, self.back_to, ssid, password or None, "movil",
                                       retry=lambda: Movil(self.app, self.back_to), before=stop))

    def _cleanup(self):
        Job(self._stopper())

    def _stopper(self):
        """What takes the phone network down (it takes a few seconds: run it in a Job)."""
        page, self.page = self.page, None
        net, monitor = self.app.net, self.app.net_monitor

        def run():
            if page:
                page.stop()
            try:
                net.hotspot_stop()
            finally:
                monitor.paused = False
                monitor.refresh()
        return run

    def on_action(self, a):
        if a in (T.BACK, T.OK):
            if self.job:
                return          # still setting up: leave cleanly once it is done
            self._cleanup()
            self.app.go(Internet(self.app, self.back_to, focus=0))

    def draw(self, p):
        self.title(p, "Conectar con el móvil", y=40, size=50)
        if self.state == "error":
            p.text_block(self.error, 64, 150, 1152, 36, E.TEXT_SOFT, line_h=1.35)
            return
        steps = [(self.qr_join, "1", "Apunta con la cámara del móvil a este código",
                  f"El móvil se une a la red «{red.HOTSPOT_SSID}»"),
                 (self.qr_page, "2", "Si no se abre sola la página, apunta a este otro",
                  "En ella eliges tu wifi y escribes la contraseña")]
        for i, (matrix, num, line1, line2) in enumerate(steps):
            x, y, w, h = 64 + i * (556 + 40), 124, 556, 288
            active = (self.state in ("preparing", "waiting") and i == 0) or (self.state == "phone" and i == 1)
            p.box(x, y, w, h, E.BUTTON if active else E.HELP_BG, radius=18,
                  border=4 if active else 0, border_color=E.YELLOW)
            p.box(x + 26, y + 26, 236, 236, E.TEXT, radius=12)
            if matrix:
                draw_qr(p, matrix, x + 26 + 12, y + 26 + 12, 212)
            tx, tw = x + 26 + 236 + 26, w - 26 - 236 - 26 - 22
            ty = y + 40
            p.text(num, tx, ty, 54, E.YELLOW, bold=True)
            ty += 54 * 1.2 + 8
            ty += p.text_block(line1, tx, ty, tw, 28, E.TEXT, bold=True, line_h=1.25, max_lines=3) + 8
            p.text_block(line2, tx, ty, tw, 22, E.TEXT_SOFT, line_h=1.3, max_lines=4)
        y = 436
        p.box(64, y, 1152, 100, E.HELP_BG, radius=16)
        p.spinner(124, y + 50, 26, 5, self.t)
        msg = {"preparing": "Preparando la red para el móvil…",
               "waiting": "Esperando al móvil…",
               "phone": "Móvil conectado. Elige tu wifi en el móvil…"}[self.state]
        p.text(msg, 176, y + 50, 34, E.TEXT, anchor="midleft")
        if self.password and self.state == "waiting":
            p.text_block(f"Si el código no funciona: red «{red.HOTSPOT_SSID}», contraseña "
                         f"{self.password}, y luego abre {self.url}", 64, y + 116, 1152, 22,
                         E.TEXT_MUTED, max_lines=2)


def triangle(p, cx, cy, up):
    s = 14
    pts = [(cx - s, cy + s / 2), (cx + s, cy + s / 2), (cx, cy - s / 2)] if up else \
          [(cx - s, cy - s / 2), (cx + s, cy - s / 2), (cx, cy + s / 2)]
    pygame.draw.polygon(p.surf, E.YELLOW, [p.pt(*q) for q in pts])


def red_page(networks, host):
    from ..web_wifi import WifiPage
    for port in red.WEB_PORTS:        # 80 needs the service's permission; 8080 always works
        try:
            return WifiPage(networks, host, port)
        except OSError:
            if port == red.WEB_PORTS[-1]:
                raise


def qr_matrix(text):
    import qrcode
    q = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
    q.add_data(text)
    q.make(fit=True)
    return q.get_matrix()


def draw_qr(p, matrix, x, y, size):
    n = len(matrix)
    cell = size / n
    for r, row in enumerate(matrix):
        c0 = None
        for c in range(n + 1):
            dark = c < n and row[c]
            if dark and c0 is None:
                c0 = c
            elif not dark and c0 is not None:
                # one rectangle per run of dark modules; shared edges round the same way
                x0, y0 = p.pt(x + c0 * cell, y + r * cell)
                x1, y1 = p.pt(x + c * cell, y + (r + 1) * cell)
                pygame.draw.rect(p.surf, E.BG, pygame.Rect(x0, y0, x1 - x0, y1 - y0))
                c0 = None


# ---------------------------------------------------------------- USB stick
class Pendrive(_Base):
    ok_help = "volver"

    def on_action(self, a):
        if a in (T.BACK, T.OK):
            self.app.go(Internet(self.app, self.back_to, focus=2))

    def draw(self, p):
        p.text_block("Conectar con un pendrive", 64, 48, 640, 54, E.TEXT, bold=True, line_h=1.12)
        y = 48 + 54 * 1.12 * 2 + 24
        y += 24 + p.text_block("Mete un pendrive que tenga un archivo llamado wifi.txt. En cuanto "
                               "lo enchufes, me conecto yo solo.", 64, y, 640, 34, E.TEXT_SOFT,
                               line_h=1.4)
        p.text_block("Sirve cualquier pendrive, también el de las películas. Se pueden poner "
                     "varias redes, una debajo de otra.", 64, y, 640, 28, E.TEXT_MUTED, line_h=1.4)
        x, w = 746, 470
        p.text("Así es el archivo por dentro:", x, 60, 26, E.TEXT_SOFT)
        p.box(x, 104, w, 300, (244, 241, 234), radius=14)
        lines = ["red: MiFibra-21C4", "contraseña: tu clave", "", "red: Móvil de Carlos",
                 "contraseña: otra clave"]
        for i, line in enumerate(lines):
            p.text(line, x + 30, 134 + i * 46, 30, E.ON_YELLOW)


# ---------------------------------------------------------------- connecting / result
class Conectando(_Base):
    ok_help = None
    animated = True

    def __init__(self, app, back_to, ssid, password, origin, retry, before=None):
        super().__init__(app, back_to)
        self.ssid = ssid
        self.origin = origin
        self.retry = retry
        self.t = 0.0

        def run():
            if before:
                before()        # the phone network must be gone before joining another
            return app.net.connect(ssid, password)
        self.job = Job(run)

    def update(self, dt):
        self.t += dt
        if self.job.done:
            ok = not self.job.error and self.job.result and self.job.result[0]
            self.app.net_monitor.refresh()
            self.app.go(Resultado(self.app, self.back_to, self.ssid, bool(ok), self.retry))

    def draw(self, p):
        p.spinner(640, 230, 70, 11, self.t)
        p.text_block(f"Conectando a «{self.ssid}»…", 100, 340, 1080, 60, E.TEXT, bold=True,
                     align="center", max_lines=2)
        sub = {"movil": "Me ha llegado la contraseña desde el móvil.",
               "pendrive": "He encontrado los datos en el pendrive."}.get(self.origin,
                                                                       "Un momento, por favor.")
        p.text_block(sub, 100, 440, 1080, 36, E.TEXT_SOFT, align="center")


class Resultado(_Base):
    def __init__(self, app, back_to, ssid, ok, retry):
        super().__init__(app, back_to)
        self.ssid = ssid
        self.ok = ok
        self.retry = retry
        self.focus = 0

    @property
    def ok_help(self):
        return "aceptar"

    def items(self):
        return ["Volver a las películas"] if self.ok else ["Probar otra vez", "Volver"]

    def on_action(self, a):
        n = len(self.items())
        if a == T.LEFT and self.focus > 0:
            self.focus -= 1
        elif a == T.RIGHT and self.focus < n - 1:
            self.focus += 1
        elif a == T.BACK:
            self.app.go(self.back_to if self.ok else Internet(self.app, self.back_to))
            return
        elif a == T.OK:
            if self.ok:
                self.app.go(self.back_to)
            elif self.focus == 0:
                self.app.go(self.retry())
            else:
                self.app.go(Internet(self.app, self.back_to))
            return
        else:
            return
        self.app.dirty = True

    def draw(self, p):
        if self.ok:
            cx, cy, r = 640, 190, 80
            p.circle(cx, cy, r, E.YELLOW, width=7)
            pts = [(cx - 34, cy + 4), (cx - 8, cy + 30), (cx + 38, cy - 24)]
            pygame.draw.lines(p.surf, E.YELLOW, False, [p.pt(*q) for q in pts], max(2, p.s(9)))
            p.text("Ya hay internet", 640, 310, 64, E.TEXT, bold=True, anchor="midtop")
            p.text_block(f"Conectado a «{self.ssid}». La recordaré para la próxima vez.", 100, 410,
                         1080, 36, E.TEXT_SOFT, align="center", max_lines=2)
            y = 500
        else:
            p.text("No he podido conectar", 640, 170, 60, E.TEXT, bold=True, anchor="midtop")
            p.text_block("Seguramente la contraseña no es correcta. Revísala con calma: las "
                         "mayúsculas cuentan.", 140, 270, 1000, 36, E.TEXT_SOFT, line_h=1.35,
                         align="center")
            y = 420
        items = self.items()
        widths = [p.text_width(t, 34, True) + 88 for t in items]
        x = 640 - (sum(widths) + 20 * (len(items) - 1)) / 2
        for i, (label, w) in enumerate(zip(items, widths)):
            bg, fg, ring = button_colours(i == self.focus)
            p.box(x, y, w, 80, bg, radius=14, border=4 if ring else 0, border_color=ring)
            p.text(label, x + w / 2, y + 40, 34, fg, bold=True, anchor="center")
            x += w + 20


# ---------------------------------------------------------------- wifi.txt
class WifiTxt:
    """Reads wifi.txt from a stick in the background, saves its networks and joins one
    if there is no internet. Reports back with a notice on whatever screen is open."""

    def __init__(self, app, path):
        self.app = app
        self.job = Job(self._run, path)

    def _run(self, path):
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            nets = red.parse_wifi_txt(f.read(4096))
        if not nets:
            return "empty", None
        net = self.app.net
        for n in nets:
            net.add_saved(n["ssid"], n["password"])
        if self.app.net_monitor.status["online"]:
            return "saved", len(nets)
        for n in nets:
            ok, _ = net.connect(n["ssid"], None)
            if ok:
                return "joined", n["ssid"]
        return "failed", len(nets)

    def poll(self):
        """Notice text once finished, else None."""
        if not self.job.done:
            return None
        self.app.net_monitor.refresh()
        if self.job.error:
            return "No he podido leer el archivo wifi.txt"
        what, data = self.job.result
        if what == "joined":
            return f"Conectado a «{data}» con el pendrive"
        if what == "saved":
            return "He guardado la wifi del pendrive" if data == 1 else f"He guardado {data} redes del pendrive"
        if what == "failed":
            return "Wifi del pendrive guardada, pero no conecta"
        return "El archivo wifi.txt está vacío"
