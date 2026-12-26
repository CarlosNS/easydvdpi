#!/bin/sh
# Puts the version published on GitHub on a Raspberry that already has the player, by hand
# (over ssh, also from a phone). Needed once, to get the first version that updates itself:
#
#   curl -fsSL https://raw.githubusercontent.com/CarlosNS/easydvdpi/HEAD/scripts/poner_version.sh | sh
#
# With another branch:  ... | sh -s -- BRANCH
# Keeps the folder there was as <folder>.anterior, and puts it back if the new one fails.
set -eu

main() {
  ref="${1:-HEAD}"
  unit=/etc/systemd/system/dvdpapa.service
  dir=$(sed -n 's/^WorkingDirectory=//p' "$unit" 2>/dev/null || true)
  user=$(sed -n 's/^User=//p' "$unit" 2>/dev/null || true)
  if [ -z "$dir" ] || [ ! -d "$dir/app" ]; then
    echo "No encuentro el reproductor instalado. Usa scripts/instalar.sh."; exit 1
  fi
  if [ "$(id -un)" != "$user" ]; then
    echo "Entra con el usuario $user, que es el del reproductor."; exit 1
  fi

  echo "== Bajando el reproductor"
  new=$(mktemp -d "$dir.nueva.XXXXXX")
  trap 'rm -rf "$new"' EXIT
  curl -fsSL "https://codeload.github.com/CarlosNS/easydvdpi/tar.gz/$ref" -o "$new/codigo.tar.gz"
  mkdir "$new/codigo" "$new/datos"
  tar -xzf "$new/codigo.tar.gz" -C "$new/codigo" --strip-components=1

  echo "== Probándolo antes de ponerlo"
  [ -f "$new/codigo/lanzador.py" ] || { echo "Esa versión no sabe actualizarse sola."; exit 1; }
  (cd "$new/codigo" && DVDPAPA_DATOS="$new/datos" python3 -m app --comprobar)

  echo "== Poniéndolo en $dir"
  # what is only in the folder in use, never in the repository
  for own in .datos .venv; do
    if [ -e "$dir/$own" ]; then cp -a "$dir/$own" "$new/codigo/"; fi
  done
  sudo cp "$unit" "$unit.anterior"
  rm -rf "$dir.anterior"
  mv "$dir" "$dir.anterior"
  mv "$new/codigo" "$dir"
  sed -e "s|@USER@|$user|" -e "s|@DIR@|$dir|g" "$dir/system/dvdpapa.service" \
    | sudo tee "$unit" >/dev/null
  sudo systemctl daemon-reload
  sync
  sudo systemctl restart dvdpapa.service

  echo "== Comprobando que aguanta (25 segundos)"
  sleep 25
  if [ "$(systemctl is-active dvdpapa.service)" = active ] &&
     [ "$(systemctl show -p NRestarts --value dvdpapa.service)" = 0 ]; then
    echo "Listo: versión $(cat "$dir/VERSION"). Desde ahora se actualiza solo."
  else
    echo "No arranca bien: vuelvo a poner el de antes."
    rm -rf "$dir"
    mv "$dir.anterior" "$dir"
    sudo mv "$unit.anterior" "$unit"
    sudo systemctl daemon-reload
    sudo systemctl restart dvdpapa.service
    exit 1
  fi
}

main "$@"
