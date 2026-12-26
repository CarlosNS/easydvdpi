#!/bin/sh
# Prepares a Raspberry Pi OS Lite (64-bit) for the player. Safe to run again.
# Usage, on the Pi, from the repo folder:  sh scripts/instalar.sh
set -e
cd "$(dirname "$0")/.."

echo "== Paquetes"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
  mpv ffmpeg python3-pygame python3-guessit python3-evdev python3-requests python3-qrcode \
  fonts-atkinson-hyperlegible exfatprogs ntfs-3g python3-venv

echo "== Montaje automático de USB y DVD (solo lectura)"
sudo install -m 644 system/99-dvdpapa-montaje.rules /etc/udev/rules.d/
sudo mkdir -p /media/dvdpapa
sudo udevadm control --reload-rules

echo "== Permisos: teclas del mando (input) y pantalla (video, render)"
sudo usermod -aG input,video,render,audio,cdrom,netdev "$USER"

# Network: the player can list wifi networks, join them and create the phone setup network
sudo install -D -m 644 system/dvdpapa-portal.conf /etc/NetworkManager/dnsmasq-shared.d/dvdpapa.conf
sudo install -m 644 system/50-dvdpapa-red.rules system/50-dvdpapa-apagar.rules /etc/polkit-1/rules.d/

echo "== Ajuste automático de subtítulos (en su propio entorno)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/dvdpapa"
mkdir -p "$DATA"
"$DATA/sync-venv/bin/python" -c "import numpy, webrtcvad" 2>/dev/null || {
  python3 -m venv "$DATA/sync-venv" && "$DATA/sync-venv/bin/pip" install -q numpy webrtcvad-wheels
} || echo "Aviso: no se ha podido instalar el ajuste automático; quedan los botones Antes / Después."

echo "== Pantalla «Arrancando…»"
sudo mkdir -p /usr/local/lib/dvdpapa
sudo python3 -m app.arranque /usr/local/lib/dvdpapa
sudo install -m 755 system/pantalla-arranque.sh /usr/local/lib/dvdpapa/
sudo install -m 644 system/98-dvdpapa-arranque.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules

echo "== Arranque: la app ocupa la tele desde que se enciende"
APP_DIR="$(pwd)"
for unit in dvdpapa.service dvdpapa-precarga.service; do
  sed -e "s|@USER@|$USER|" -e "s|@DIR@|$APP_DIR|g" "system/$unit" \
    | sudo tee "/etc/systemd/system/$unit" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl disable getty@tty1.service
sudo systemctl enable dvdpapa.service dvdpapa-precarga.service
bash scripts/arranque_limpio.sh

echo "Listo. Reinicia la Raspberry (sudo reboot) y arrancará sola en la tele."
