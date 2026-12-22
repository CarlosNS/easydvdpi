"""Save API keys without them passing through anyone else:

  python3 -m app.clave                  TMDB (titles and covers)
  python3 -m app.clave opensubtitles    OpenSubtitles (subtitle search)

Typed hidden, stored only in config.json in the data folder (readable only by this
user), never in the repository."""

import getpass
import json
import os
import sys

from . import ajustes


def _save(config):
    path = os.path.join(ajustes.data_dir(), "config.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def tmdb(config):
    print("Pega la clave de TMDB (la «clave de API» o el «token de acceso de lectura»).")
    print("No se verá mientras la pegas. Intro para terminar.")
    key = getpass.getpass("Clave: ").strip()
    if not key:
        print("No has escrito nada; no cambio nada.")
        return
    config["tmdb_key"] = key
    _save(config)
    from .metadatos import Http
    try:
        Http(key).json("/configuration")
        print("Clave guardada y comprobada: TMDB responde.")
    except Exception as e:
        print(f"Clave guardada, pero TMDB no la acepta ahora mismo ({e.__class__.__name__}).")


def opensubtitles(config):
    print("Pega la clave de API de OpenSubtitles (no se verá). Intro para terminar.")
    key = getpass.getpass("Clave de API: ").strip()
    if not key:
        print("No has escrito nada; no cambio nada.")
        return
    config["opensubtitles_key"] = key
    print("Opcional: tu usuario y contraseña de opensubtitles.com dan más descargas al día.")
    user = input("Usuario (Intro para saltar): ").strip()
    if user:
        config["opensubtitles_user"] = user
        config["opensubtitles_password"] = getpass.getpass("Contraseña (no se verá): ")
    _save(config)
    from .subtitulos import Client
    c = Client(config)
    try:
        langs = c._call("GET", "/infos/languages").get("data", [])
        es = sorted(l.get("language_code") for l in langs
                    if "spanish" in (l.get("language_name") or "").lower())
        print(f"Clave guardada y comprobada. Códigos de español: {', '.join(es)}")
        c._login()
        if user:
            print("Usuario comprobado." if c.token else "La clave va bien, pero el usuario o la contraseña no.")
    except Exception as e:
        print(f"Clave guardada, pero OpenSubtitles no responde bien ahora mismo ({e.__class__.__name__}).")


def main():
    config = ajustes.load_config()
    which = sys.argv[1].lower() if len(sys.argv) > 1 else "tmdb"
    (opensubtitles if which.startswith("open") else tmdb)(config)


if __name__ == "__main__":
    main()
