"""Drive the app without a screen and save a PNG of each step.

  python scripts/capturas.py OUT_DIR [--tam 1920x1080]

Builds a fake USB stick with oddly named (empty) video files, so it also shows how
the names are cleaned up."""

import argparse
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAKE_FILES = [
    "CASABLANCA_1942_DVDRip.XviD-ESP.avi",
    "lo.que.el.viento.se.llevo.1939.cd1.avi",
    "lo.que.el.viento.se.llevo.1939.cd2.avi",
    "bueno feo malo (1966) [spanish].mp4",
    "La.Gran.Evasion.1963.x264.dual.mp4",
    "Ben-Hur.1959.DVDRip.spa.avi",
    "Los siete magnificos 1960.avi",
    "Peliculas viejas/EL_HOMBRE_TRANQUILO_1952_castellano.avi",
    "sample-casablanca.avi",
]


def _fake_covers():
    """Pretend TMDB already answered: cache entries with plain generated pictures."""
    import json
    import pygame
    from app import metadatos
    pygame.init()
    folder = os.path.join(os.environ["DVDPAPA_DATOS"], "metadatos")
    os.makedirs(os.path.join(folder, "portadas"), exist_ok=True)
    films = [("Casablanca", "1942", "Casablanca"), ("Ben-Hur", "1959", "Ben-Hur"),
             ("Lo que el viento se llevo", "1939", "Lo que el viento se llevó"),
             ("La Gran Evasion", "1963", "La gran evasión")]
    cache = {}
    for i, (name, year, title) in enumerate(films):
        img = pygame.Surface((500, 750))
        for y in range(750):
            img.fill((40 + i * 40, 60 + y // 12, 120 - i * 20), (0, y, 500, 1))
        pygame.draw.circle(img, (230, 220, 190), (250, 300), 120)
        pygame.image.save(img, os.path.join(folder, "portadas", f"{i}.jpg"))
        cache[metadatos.Library.key_for(name, year)] = {
            "tmdb_id": i, "title": title, "year": year, "overview": "", "poster": f"{i}.jpg",
            "runtime": 100 + i * 20}
    with open(os.path.join(folder, "cache.json"), "w", encoding="utf-8") as f:
        json.dump(cache, f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--tam", default="1280x720")
    ap.add_argument("--progreso", action="store_true", help="pretend Ben-Hur is half seen")
    ap.add_argument("--internet", action="store_true", help="walk the 'Conectar a internet' screens")
    ap.add_argument("--carpeta", help="use a real folder (e.g. a mounted stick) instead of fakes")
    ap.add_argument("--corriente", action="store_true", help="pretend the power is low")
    ap.add_argument("--portadas", action="store_true", help="fill the cache with test covers")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    os.environ.setdefault("DVDPAPA_DATOS", tempfile.mkdtemp(prefix="dvdpapa-datos-"))

    stick = args.carpeta or tempfile.mkdtemp(prefix="dvdpapa-usb-")
    for name in ([] if args.carpeta else FAKE_FILES):
        path = os.path.join(stick, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "wb").close()
    if not args.carpeta:
        open(os.path.join(stick, "CASABLANCA_1942_DVDRip.XviD-ESP.srt"), "w").close()

    if "--portadas" in sys.argv:
        _fake_covers()
    if "--progreso" in sys.argv:
        import json
        with open(os.path.join(os.environ["DVDPAPA_DATOS"], "progreso.json"), "w") as f:
            json.dump({"Ben-Hur.1959.DVDRip.spa.avi|0":
                       {"part": 0, "pos": 1817, "left": 4303, "total": 6120, "ts": 0}}, f)
    from app.principal import App
    from app import teclas as T
    import pygame

    w, h = (int(v) for v in args.tam.split("x"))
    app = App(window=True, size=(w, h), folder=stick, headless=True)
    n = [0]

    def shot(name, seconds=0.0):
        steps = max(1, int(seconds * 30))
        for _ in range(steps):
            app.tick(1 / 30)
        app.render()
        n[0] += 1
        pygame.image.save(app.surface, os.path.join(args.out, f"{n[0]:02d}-{name}.png"))

    def press(*actions):
        for a in actions:
            app.handle_action(a)

    import time
    app._last_media_poll = -10
    shot("enchufa")
    app.watcher.plug(True)
    app._last_media_poll = -10
    shot("leyendo", 0.8)
    while getattr(app.screen, "scanner", None) and not app.screen.scanner.done:
        time.sleep(0.1)
    shot("lista", 1.0)
    if args.carpeta:
        end = time.monotonic() + 25        # titles and covers arrive from TMDB meanwhile
        while time.monotonic() < end:
            app.tick(1 / 30)
            time.sleep(1 / 30)
        shot("lista-portadas")
        if args.corriente:
            app.power.fake = True
            press(T.UP, T.LEFT)
            shot("corriente-chip")
            press(T.OK)
            shot("corriente-explicacion")
            press(T.OK)
        press(T.OK)
        time.sleep(0.2)
        shot("ficha")
        press(T.DOWN, T.OK)
        shot("sinopsis")
        long = app.screen.movie.overview
        app.screen.movie.overview = long * 4
        shot("sinopsis-larga")
        app.screen.movie.overview = long
        m = app.screen.movie
        press(T.OK)
        real = m.title, app.progress.get
        m.title = "El cuento de las comadrejas y los demás animales"
        app.progress.get = lambda _: {"pos": 1817, "part": 0, "left": 4303, "total": 6120}
        shot("ficha-seis-botones")
        m.title, app.progress.get = real
        from app import sincro
        from app.pantallas.buscar import Buscar
        b = Buscar(app, app.screen, m)
        b.flow.job = None
        b.flow.progress = sincro.Progress()
        b.flow.progress.feed("P 42 1")
        b.flow.progress.round_at -= 45
        b.flow.state = "syncing"
        back = app.screen
        app.screen = b
        b.update = lambda dt: None
        shot("descarga-ajustando")
        b.flow.state = "asking"
        shot("descarga-pregunta")
        app.screen = back
        press(T.BACK, T.BACK)
        shot("apagar")
        press(T.RIGHT, T.OK)
        shot("apagando")
        app.go(back)
        press(T.BACK, T.RIGHT, T.RIGHT, T.OK)
        time.sleep(0.2)
        shot("ficha-2")
        print("Capturas en", args.out)
        return
    if args.internet:
        _internet(app, shot, press, T, args.out)
        print("Capturas en", args.out)
        return
    press(T.RIGHT, T.DOWN)
    shot("lista-foco")
    press(T.DOWN)
    shot("lista-baja")
    press(T.UP, T.UP, T.LEFT, T.LEFT)
    press(T.OK)
    time.sleep(0.2)
    shot("ficha")
    press(T.UP)
    press(T.DOWN, T.OK)
    shot("tamano")
    press(T.RIGHT, T.DOWN, T.RIGHT)
    shot("tamano-cambiado")
    press(T.OK)
    shot("ficha-aviso")
    app.watcher.plug(False)
    app._last_media_poll = -10
    shot("quitado")
    print("Capturas en", args.out)


def _internet(app, shot, press, T, out):
    import time
    import urllib.parse
    import urllib.request

    def wait(cond, limit=6.0):
        end = time.monotonic() + limit
        while time.monotonic() < end and not cond():
            app.tick(1 / 30)
            time.sleep(0.03)

    press(T.UP)
    shot("internet-indicador")
    press(T.OK)
    wait(lambda: app.screen.saved)
    shot("internet-menu")
    press(T.DOWN, T.OK)
    wait(lambda: app.screen.networks is not None)
    shot("internet-redes")
    press(T.DOWN, T.DOWN, T.OK)                      # vodafone7B10 (saved one comes first)
    press(T.RIGHT, T.RIGHT, T.OK, T.DOWN, T.RIGHT, T.OK, T.UP, T.UP, T.OK)
    shot("internet-teclado")
    press(T.DOWN, T.DOWN, T.DOWN, T.DOWN, T.RIGHT, T.RIGHT, T.RIGHT, T.RIGHT, T.OK)
    shot("internet-conectando", 0.3)
    wait(lambda: type(app.screen).__name__ == "Resultado")
    shot("internet-fallo")
    press(T.RIGHT, T.OK)                             # Volver -> menu
    wait(lambda: app.screen.saved)
    press(T.DOWN, T.DOWN, T.OK)
    shot("internet-pendrive")
    press(T.BACK, T.UP, T.UP, T.OK)
    wait(lambda: getattr(app.screen, "state", "") == "waiting")
    shot("internet-movil")
    with urllib.request.urlopen("http://127.0.0.1:8080/", timeout=5) as r:
        with open(os.path.join(out, "pagina-movil.html"), "wb") as f:
            f.write(r.read())
    wait(lambda: app.screen.state == "phone")
    shot("internet-movil-2")
    data = urllib.parse.urlencode({"red": "MiFibra-21C4", "clave": "larga1234"}).encode()
    urllib.request.urlopen("http://127.0.0.1:8080/conectar", data=data, timeout=5).read()
    wait(lambda: type(app.screen).__name__ == "Resultado")
    shot("internet-ok")
    press(T.OK)
    shot("internet-lista-con-internet", 0.2)


if __name__ == "__main__":
    main()
