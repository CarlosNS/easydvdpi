"""The page the phone opens (second QR code): pick a wifi network and type its password.

A tiny HTTP server that only runs while the 'Con el móvil' screen is open, listening
on the Pi's own temporary network (not on the home network). It never connects by
itself: it hands the choice to the TV screen through `pending()`."""

import html
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fuentes")

STYLE = """
@font-face{font-family:A;src:url(/f/r.otf)}@font-face{font-family:A;font-weight:700;src:url(/f/b.otf)}
*{box-sizing:border-box}body{margin:0;background:#0E1116;color:#fff;font-family:A,Verdana,sans-serif}
main{max-width:460px;margin:0 auto;padding:32px 20px 28px;display:flex;flex-direction:column;gap:18px}
small{font-size:15px;color:#9AA3AF}h1{margin:0;font-size:30px;line-height:1.15}
fieldset{border:0;margin:0;padding:0;display:flex;flex-direction:column;gap:10px}
legend,label.t{font-size:18px;font-weight:700;margin-bottom:10px}
.r{display:flex;align-items:center;gap:14px;padding:14px 16px;border-radius:12px;background:#1E2530;font-size:19px;font-weight:700;border:3px solid transparent}
.r input{width:22px;height:22px;accent-color:#FFD23F;margin:0}
.r span{flex:1}.r em{font-style:normal;font-size:14px;font-weight:400;opacity:.85}
.r:has(input:checked){background:#FFD23F;color:#0E1116;border-color:#fff}
.p{display:flex;gap:8px}
.p input{flex:1;min-width:0;height:54px;padding:0 14px;border-radius:10px;border:2px solid #9AA3AF;font:inherit;font-size:20px}
.p button{height:54px;padding:0 14px;border-radius:10px;border:2px solid #2A3240;background:#1E2530;color:#fff;font:inherit;font-weight:700}
.go{height:60px;border-radius:14px;border:0;background:#FFD23F;color:#0E1116;font:inherit;font-size:22px;font-weight:700}
p{margin:0;font-size:15px;line-height:1.4;color:#9AA3AF}.big{font-size:19px;color:#D5DAE1}
:focus-visible{outline:3px solid #FFD23F;outline-offset:2px}
"""


def page(networks):
    rows = []
    for i, n in enumerate(networks[:12]):
        note = "Guardada" if n.get("saved") else ("Abierta" if not n.get("secure") else
                                                  ["Llega poco", "Llega regular", "Llega bien", "Llega muy bien"][
                                                      min(3, max(0, n.get("signal", 0) // 25))])
        rows.append(
            f'<label class="r"><input type="radio" name="red" value="{html.escape(n["ssid"], quote=True)}"'
            f'{" checked" if i == 0 else ""}><span>{html.escape(n["ssid"])}</span><em>{note}</em></label>')
    if not rows:
        rows.append("<p>No veo ninguna red. Acércate un poco más al reproductor y recarga la página.</p>")
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Conectar el reproductor</title>
<style>{STYLE}</style></head><body><main>
<div><small>Reproductor de películas</small><h1>Conectarlo a internet</h1></div>
<form method="post" action="/conectar" style="display:flex;flex-direction:column;gap:18px">
<fieldset><legend>1. Elige tu wifi</legend>{"".join(rows)}</fieldset>
<div><label class="t" for="clave">2. Escribe la contraseña</label>
<div class="p" style="margin-top:10px"><input id="clave" name="clave" type="text" autocomplete="off" autocapitalize="off" spellcheck="false">
<button type="button" onclick="var c=document.getElementById('clave');var v=c.type=='text';c.type=v?'password':'text';this.textContent=v?'Mostrar':'Ocultar'">Ocultar</button></div></div>
<button class="go" type="submit">Conectar</button>
</form>
<p>La contraseña va directa al reproductor por su propia red; no pasa por internet. Cuando acabes, el móvil vuelve solo a tu wifi.</p>
</main></body></html>"""


DONE = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Listo</title><style>{STYLE}</style></head>
<body><main style="min-height:80vh;justify-content:center;text-align:center">
<h1>¡Listo! Mira la tele</h1><p class="big">El reproductor se está conectando. Ya puedes cerrar esta página.</p>
</main></body></html>"""


class WifiPage:
    def __init__(self, networks, host, port):
        self.networks = networks
        self.visited = False
        self._pending = None
        self._lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, body, kind="text/html; charset=utf-8"):
                data = body if isinstance(body, bytes) else body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path in ("/f/r.otf", "/f/b.otf"):
                    name = "AtkinsonHyperlegible-Regular.otf" if self.path == "/f/r.otf" \
                        else "AtkinsonHyperlegible-Bold.otf"
                    try:
                        with open(os.path.join(FONT_DIR, name), "rb") as f:
                            return self._send(200, f.read(), "font/otf")
                    except OSError:
                        return self._send(404, "")
                owner.visited = True
                self._send(200, page(owner.networks))   # any other path: phones probing for a portal too

            def do_POST(self):
                size = min(int(self.headers.get("Content-Length") or 0), 4096)
                form = parse_qs(self.rfile.read(size).decode("utf-8", "replace"))
                ssid = (form.get("red") or [""])[0]
                password = (form.get("clave") or [""])[0]
                if not ssid:
                    return self._send(200, page(owner.networks))
                with owner._lock:
                    owner._pending = (ssid, password)
                self._send(200, DONE)

        self.port = port
        self.server = ThreadingHTTPServer((host, port), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def pending(self):
        """(ssid, password) once the phone sent them, else None."""
        with self._lock:
            p, self._pending = self._pending, None
            return p

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
