"""Start the player.

  python -m app                     full screen on the Pi, a window on a PC
  python -m app --carpeta D:/pelis  simulate a USB stick with that folder (F2 plug, F3 unplug)
"""

import argparse

from .principal import App


def main():
    ap = argparse.ArgumentParser(prog="python -m app", description="Reproductor DVD papá")
    ap.add_argument("--carpeta", help="folder that pretends to be a USB stick (F2/F3)")
    ap.add_argument("--ventana", action="store_true", help="always use a window")
    ap.add_argument("--pantalla-completa", action="store_true", help="always full screen")
    ap.add_argument("--tam", default="1280x720", help="window size, e.g. 1920x1080")
    args = ap.parse_args()
    window = True if args.ventana else (False if args.pantalla_completa else None)
    w, h = (int(v) for v in args.tam.lower().split("x"))
    App(window=window, size=(w, h), folder=args.carpeta).run()


if __name__ == "__main__":
    main()
