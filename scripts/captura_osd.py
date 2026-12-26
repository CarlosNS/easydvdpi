"""Pictures of the in-film menu without a TV: builds the same ASS that mpv receives
and burns it with ffmpeg (same libass library as mpv) over a fake film frame.

  python3 scripts/captura_osd.py OUT_DIR
"""

import os
import subprocess
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DVDPAPA_DATOS", tempfile.mkdtemp(prefix="dvdpapa-datos-"))
os.environ["SDL_VIDEODRIVER"] = "dummy"

import pygame  # noqa: E402

from app import ajustes, estilo as E, teclas as T  # noqa: E402
from app.pantallas.reproduccion import Reproduccion  # noqa: E402
from app.ui import Painter  # noqa: E402

HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Atkinson Hyperlegible,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


class FakePlayer:
    paused = False
    position = 2537
    duration = 6120
    has_spanish_subs = True
    audio_tracks = []
    audio_id = None

    def audio_name(self): return dict(self.audio_tracks).get(self.audio_id, "")

    def next_audio(self):
        ids = [i for i, _ in self.audio_tracks]
        self.audio_id = ids[(ids.index(self.audio_id) + 1) % len(ids)]
        return self.audio_name()

    def toggle_pause(self): pass
    def set_pause(self, on): self.paused = on
    def set_property(self, *a): pass
    def apply_sub_style(self, *a): pass
    def overlay(self, ass): pass
    def get_property(self, name, cb): cb(None)


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    pygame.init()
    surf = pygame.display.set_mode((1920, 1080))
    Painter(surf).scene()
    bg = os.path.join(out, "fondo.png")
    pygame.image.save(surf, bg)

    from app.sincro import Delays
    app = types.SimpleNamespace(settings=ajustes.Settings(), player=FakePlayer(),
                                stop_playback=lambda: None, delays=Delays())
    movie = types.SimpleNamespace(title="Lo que el viento se llevó", parts=["x.mkv"],
                                  filename="x.mkv")
    screen = Reproduccion(app, movie, back_to=None)

    def shot(name):
        ass = screen.build()
        path = os.path.join(out, name + ".ass")
        with open(path, "w", encoding="utf-8") as f:
            f.write(HEADER)
            for ev in ass.split("\n"):
                if ev:
                    f.write(f"Dialogue: 0,0:00:00.00,0:00:05.00,Default,,0,0,0,,{ev}\n")
        png = os.path.join(out, name + ".png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", bg, "-vf",
                        f"subtitles={path}:fontsdir={E.FONTS_DIR}", "-frames:v", "1", png],
                       check=True)
        print(png)

    screen.on_action(T.OK)
    shot("1-menu")
    screen.on_action(T.RIGHT)
    screen.on_action(T.OK)
    shot("2-tamano")
    screen.on_action(T.RIGHT)
    screen.on_action(T.DOWN)
    shot("3-tamano-cambiado")
    screen.on_action(T.OK)
    app.player.paused = True
    shot("4-pausa-aviso")
    app.player.paused = False
    screen.notice = ""
    screen.on_action(T.OK)            # menu bar
    screen.on_action(T.RIGHT)
    screen.on_action(T.RIGHT)
    shot("5-menu-ajustar")
    screen.on_action(T.OK)
    shot("6-ajustar")
    screen.on_action(T.LEFT)
    for _ in range(3):
        screen.on_action(T.OK)
    shot("7-ajustar-antes")
    from app import sincro
    screen.sync_progress = sincro.Progress()
    screen.sync_progress.feed("P 42 1")
    screen.sync_progress.round_at -= 45
    screen.sync_job = types.SimpleNamespace(done=False)
    screen.adjust_focus = 1
    shot("8-ajustar-escuchando")
    screen.sync_job = None
    app.player.paused = True
    screen.mode = None
    screen.on_action(T.OK)
    shot("8b-pausa-con-menu")
    app.player.paused = False
    screen._close_menu()
    screen.on_action(T.RIGHT)         # straight to the timeline
    screen.on_action(T.RIGHT)
    screen.on_action(T.RIGHT)
    shot("9-mover-pelicula")
    screen._close_menu()
    screen.mode = "search"
    screen.search = types.SimpleNamespace(state="asking", ask_focus=0, movie=movie)
    shot("10-pregunta-ajustar")
    screen.mode, screen.search = None, None
    app.player.audio_tracks, app.player.audio_id = [(1, "Castellano"), (2, "Japonés")], 1
    screen.on_action(T.OK)
    screen.on_action(T.RIGHT)
    shot("11-menu-idioma")
    screen.on_action(T.OK)
    shot("12-idioma-cambiado")


if __name__ == "__main__":
    main()
