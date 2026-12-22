#!/bin/sh
# Puts the 'Arrancando…' picture on the TV. udev runs it (98-dvdpapa-arranque.rules)
# each time a screen appears while starting: first the one the firmware leaves, then
# the real driver's. Installed by scripts/instalar.sh in /usr/local/lib/dvdpapa.
fb=/sys/class/graphics/fb0
size=$(tr , x < $fb/virtual_size) || exit 0
bpp=$(cat $fb/bits_per_pixel)
file=/usr/local/lib/dvdpapa/$size-$bpp.gz
[ -f "$file" ] && [ "$(cat $fb/stride)" = $((${size%x*} * bpp / 8)) ] || exit 0
# only while starting: later the screen belongs to the player
[ -e /run/dvdpapa-arrancado ] && exit 0
gzip -dc "$file" > /dev/fb0
echo 0 > $fb/blank 2>/dev/null      # light the screen up
exit 0
