#!/bin/bash
# Quiet boot: no logos, no kernel text, no blinking cursor on the TV.
#   bash scripts/arranque_limpio.sh          apply (keeps a copy of the originals)
#   bash scripts/arranque_limpio.sh deshacer put the originals back
set -euo pipefail
BOOT=/boot/firmware
[ -d "$BOOT" ] || BOOT=/boot
CMD="$BOOT/cmdline.txt"
CFG="$BOOT/config.txt"

if [ "${1:-}" = "deshacer" ]; then
  for f in "$CMD" "$CFG"; do
    [ -f "$f.antes-dvdpapa" ] && sudo cp "$f.antes-dvdpapa" "$f"
  done
  sudo rm -f /etc/cloud/cloud-init.disabled /etc/sysctl.d/99-dvdpapa.conf
  echo "Arranque como antes (se nota al reiniciar)."
  exit 0
fi

for f in "$CMD" "$CFG"; do
  [ -f "$f.antes-dvdpapa" ] || sudo cp "$f" "$f.antes-dvdpapa"
done

# cmdline.txt is ONE line: kernel messages go to tty3 instead of the TV
line=$(head -n1 "$CMD")
line=$(echo "$line" | sed -E 's/(^| )console=tty1( |$)/\1console=tty3\2/')
# loglevel=1: even "undervoltage" warnings stay out of the TV (the app shows its own)
line=$(echo "$line" | sed -E 's/ loglevel=[0-9]+//g')
# 1080p even on a 4K TV: at 4K the Pi 4 cannot draw 25 frames a second (films jump)
# and nothing looks better, since the films are DVD quality. Both HDMI ports of a Pi 4.
line=$(echo "$line" | sed -E 's/ video=HDMI-A-[12]:[^ ]*//g')
for opt in quiet loglevel=1 video=HDMI-A-1:1920x1080@60 video=HDMI-A-2:1920x1080@60 logo.nologo vt.global_cursor_default=0 consoleblank=0; do
  case " $line " in *" $opt "*) ;; *) line="$line $opt" ;; esac
done
[ -n "$line" ] && case "$line" in *root=*) ;; *) echo "cmdline.txt raro, no lo toco"; exit 1 ;; esac
echo "$line" | sudo tee "$CMD.nuevo" >/dev/null
sudo mv "$CMD.nuevo" "$CMD"

# Raspberry Pi OS sets the level again while starting (98-rpi.conf): same value there
echo 'kernel.printk = 1 4 1 3' | sudo tee /etc/sysctl.d/99-dvdpapa.conf >/dev/null

# no rainbow square from the firmware
grep -q '^disable_splash=1' "$CFG" || echo 'disable_splash=1' | sudo tee -a "$CFG" >/dev/null

# cloud-init only matters on the very first boot (Raspberry Pi Imager settings);
# afterwards it just adds ~13 s to every boot
[ -d /etc/cloud ] && sudo touch /etc/cloud/cloud-init.disabled

echo "Arranque limpio listo (se nota al reiniciar)."
