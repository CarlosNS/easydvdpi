"""The 'Arrancando…' picture shown while the Raspberry starts.

At that point nothing can draw yet, so the picture is prepared beforehand, already in
the format of the screen, one file per screen size (scripts/instalar.sh):

    python -m app.arranque OUT_DIR

system/pantalla-arranque.sh copies the right one to the screen as soon as there is one."""

import gzip
import os
import sys

import pygame

from . import estilo as E
from .consola import pixels
from .ui import Painter

SIZES = [(1920, 1080), (1280, 720), (1360, 768), (1280, 1024), (1024, 768), (720, 576),
         (720, 480), (640, 480)]


def draw(p):
    p.fill(E.BG)
    p.circle(640, 232, 92, E.YELLOW, width=10)
    pygame.draw.polygon(p.surf, E.YELLOW, [p.pt(612, 184), p.pt(612, 280), p.pt(694, 232)])
    p.text("Arrancando…", 640, 372, 72, E.TEXT, bold=True, anchor="midtop")
    p.text("Tarda unos segundos. Enseguida salen las películas.", 640, 480, 38, E.TEXT_SOFT,
           anchor="midtop")


def main(out):
    os.makedirs(out, exist_ok=True)
    pygame.font.init()
    for w, h in SIZES:
        surface = pygame.Surface((w, h), 0, 32)
        draw(Painter(surface))
        for bpp in (16, 32):
            with gzip.GzipFile(os.path.join(out, f"{w}x{h}-{bpp}.gz"), "wb", mtime=0) as f:
                f.write(pixels(surface, w, h, bpp, w * bpp // 8))


if __name__ == "__main__":
    main(sys.argv[1])
