"""Start the player.

  python -m app                     full screen on the Pi, a window on a PC
  python -m app --carpeta D:/pelis  simulate a USB stick with that folder (F2 plug, F3 unplug)
"""

import argparse
import os
import sys

from .principal import App


def check():
    """Test of a new version before using it (app/actualizar.py): every part loads and a
    menu can be drawn, without a screen."""
    import importlib
    import pkgutil
    import app
    for m in pkgutil.walk_packages(app.__path__, "app."):
        if m.name not in ("app.__main__", "app.escucha"):    # escucha has its own Python
            importlib.import_module(m.name)
    a = App(window=True, headless=True)
    a.tick(0.1)
    a.render()


def main():
    ap = argparse.ArgumentParser(prog="python -m app", description="Reproductor DVD papá")
    ap.add_argument("--carpeta", help="folder that pretends to be a USB stick (F2/F3)")
    ap.add_argument("--ventana", action="store_true", help="always use a window")
    ap.add_argument("--pantalla-completa", action="store_true", help="always full screen")
    ap.add_argument("--tam", default="1280x720", help="window size, e.g. 1920x1080")
    ap.add_argument("--comprobar", action="store_true", help="test that everything loads, and exit")
    args = ap.parse_args()
    if args.comprobar:
        check()
        return
    window = True if args.ventana else (False if args.pantalla_completa else None)
    w, h = (int(v) for v in args.tam.lower().split("x"))
    app = App(window=window, size=(w, h), folder=args.carpeta)
    app.run()
    if app.relaunch:      # same process, so the picture stays on the TV meanwhile
        os.execv(sys.executable, [sys.executable, os.environ["DVDPAPA_LANZADOR"]] + sys.argv[1:])


if __name__ == "__main__":
    main()
