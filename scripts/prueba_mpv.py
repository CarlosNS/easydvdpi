"""Check the mpv control without a screen: play, pause, jump, change subtitles, stop.

  python3 scripts/prueba_mpv.py VIDEO
"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DVDPAPA_DATOS", tempfile.mkdtemp(prefix="dvdpapa-datos-"))

from app import ajustes, medios  # noqa: E402
from app.reproductor import Player  # noqa: E402


def wait(player, seconds, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if player.poll() == "ended":
            return "ended"
        if until and until():
            return "ok"
        time.sleep(0.05)
    return "timeout"


def main():
    video = sys.argv[1]
    settings = ajustes.Settings()
    player = Player(settings, {"mpv_args": ["--vo=null", "--ao=null"]})
    movie = medios.Movie(video)
    results = []

    def check(name, ok):
        results.append((name, ok))
        print(("OK   " if ok else "FALLA"), name)

    check("mpv encontrado", player.available)
    check("arranca", player.start(movie, wid=None))
    check("conecta y avanza", wait(player, 10, lambda: player.position > 1.0) == "ok")
    check("conoce la duración", player.duration > 0)
    player.toggle_pause()
    check("pausa", wait(player, 3, lambda: player.paused) == "ok")
    pos = player.position
    time.sleep(1)
    player.poll()
    check("en pausa no avanza", abs(player.position - pos) < 0.2)
    player.toggle_pause()
    check("sigue", wait(player, 3, lambda: not player.paused) == "ok")
    before = player.position
    player.seek(5)
    check("salta 5 s", wait(player, 3, lambda: player.position >= before + 4) == "ok")
    check("elige subtítulos en español", wait(player, 5, lambda: player.has_spanish_subs is not None) == "ok"
          and player.has_spanish_subs)
    got = []
    player._send("get_property", "sid", callback=got.append)
    wait(player, 2, lambda: got)
    expected = os.environ.get("SID_ESPERADO")
    if expected:
        check(f"pista de subtítulos {expected} (completos, no forzados)", got and str(got[0]) == expected)
    done = []
    player._send_raw({"name": "osd-overlay", "id": 1, "format": "ass-events", "res_x": 1280,
                      "res_y": 720, "data": "{\\an5\\pos(640,360)}Hola"}, callback=done.append)
    check("acepta el menú encima del vídeo", wait(player, 2, lambda: done) == "ok")
    settings["sub_size"] = 3
    player.apply_sub_style()
    check("cambia subtítulos sin errores", wait(player, 0.5) != "ended")
    player.stop()
    check("se cierra", not player.running)
    sys.exit(0 if all(ok for _, ok in results) else 1)


if __name__ == "__main__":
    main()
