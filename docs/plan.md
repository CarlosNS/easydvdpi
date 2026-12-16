# Plan técnico: reproductor DVD para papá

Reproductor muy sencillo para una persona de 70 años que ve mal. Una Raspberry Pi 2 conectada a la tele lee las películas (AVI, MP4…) de un lector de DVD USB o de un pendrive y las muestra con menús grandes. Se maneja con el mando de la tele por CEC.

Prototipo visual aprobado: https://claude.ai/artifact/BZDAHvS5W6QZsM9VXhuTcR

## 1. Lo que hay (comprobado el 16-dic-2026)

| Cosa | Estado |
|---|---|
| Placa | Raspberry Pi 2 Model B Rev 1.1, 4 núcleos, 1 GB de RAM |
| Sistema | Raspberry Pi OS 13 (trixie) Lite, 32 bits (armhf), kernel 6.18 |
| Tarjeta SD | 8 GB, 3,9 GB libres |
| Red | Cable (la Pi 2 no tiene WiFi) |
| Tele | HDMI 1920x1080 a 60 Hz, driver KMS (`vc4-kms-v3d`) |
| CEC | `/dev/cec0` y `cec-ctl` ya están: CEC del kernel listo, falta probarlo con la tele |
| Reproductores | Ninguno instalado (ni mpv, ni ffmpeg, ni VLC) |
| USB | Para las pruebas, pendrive. El lector de DVD es el del padre |

## 2. Decisiones

- **Sin escritorio ni navegador.** Chromium o un escritorio son demasiado pesados para una Pi 2. La interfaz se dibuja directamente en la pantalla (KMS/DRM).
- **Interfaz en Python + pygame (SDL2 con `kmsdrm`).** Ligero, arranca rápido y permite copiar el prototipo tal cual: fondo #0E1116, foco amarillo #FFD23F con texto negro, letra Atkinson Hyperlegible.
- **Reproducción con mpv**, controlado desde la app por su socket JSON (pausa, tamaño de subtítulos con `sub-scale`, fondo con `sub-back-color`, posición para "Seguir viendo").
- **Mando por CEC del kernel.** `cec-ctl` registra la Pi como "reproductor" y las teclas del mando de la tele llegan como teclas normales. Así el mismo código sirve con teclado (pruebas) y con mando (papá). Sin libcec.
- **Detección de USB y DVD** con udev: cuando aparece `/dev/sr0` o un pendrive, se monta en solo lectura y se buscan vídeos. Al quitarlo, vuelve la pantalla "Enchufa…".
- **Títulos y portadas**: `guessit` limpia el nombre del archivo y se busca en TMDB (gratis, con clave de API, en español). Las portadas se guardan en la SD para no volver a pedirlas. Sin internet se muestra el nombre limpio.
- **Subtítulos**: primero los que vengan con la película (`.srt` al lado o pistas dentro del archivo). Si no hay, búsqueda en OpenSubtitles.com (API gratuita con cuenta; límite de descargas diario, de sobra para este uso).
- **Arranque limpio** (lo pidió Carlos): nada de mensajes técnicos. Solo una pantalla de "Arrancando…" y luego la app.
- **A prueba de tirones de enchufe**: al final, sistema de archivos en solo lectura (overlay) para que la SD no se estropee si papá desenchufa la Pi.

## 3. Riesgos y cómo los comprobamos

1. **Potencia para vídeo.** La Pi 2 decodifica H.264 (MP4 típicos) por hardware, pero los AVI XviD/DivX van por software. En calidad DVD debería ir, pero hay que medirlo en la fase 0 antes de escribir nada. Si algún formato no va fluido, se prueba bajar la salida a 720p; si aun así no, la Pi 3 de Carlos.
2. **Alimentación del lector de DVD.** Muchos lectores USB piden más corriente de la que da la Pi 2. Puede hacer falta cable en Y o un hub con alimentación. Fuente recomendada: 5 V 2,5 A.
3. **CEC con su tele.** Cada marca lo implementa a su manera. Se prueba en la fase 2; si falla, plan B: app web en el móvil (la Pi sirve una página con los mismos botones).
4. **DVD de vídeo "de tienda"** (carpetas VIDEO_TS) quedan fuera del alcance inicial: los discos de papá son de datos con AVI/MP4.

### Resultado de la fase 0 (16-dic-2026)

Prueba en la tele con 5 vídeos reales del pendrive (mpv 0.40, ffmpeg 7.1, sin escritorio):

| Vídeo | Formato | Modo | CPU media (de 400 %) | Frames perdidos |
|---|---|---|---|---|
| AVI DivX 568x296 | MPEG-4 ASP + MP3 | software | 57 % | 0 |
| MP4 720x306 | H.264 + AAC | software | 84 % | 0 |
| MKV 1024x576 | H.264 + AAC 5.1 | software | 160 % | 0 |
| MKV 1280x540 | H.264 + AAC | software | 209 % | 0 (por hardware: 163, a investigar) |
| MKV 1920x1080 | H.264 + AC3 5.1, subtítulos ASS | software | 336 % | 40 %, a saltos |
| MKV 1920x1080 | igual | hardware `v4l2m2m-copy` | 97 % | 5 |

Conclusiones para el reproductor:
- Imagen con `--vo=gpu --gpu-context=drm` como usuario `carlos`, sin sudo.
- Sonido por HDMI hay que forzarlo: `--audio-device=alsa/plughw:CARD=vc4hdmi,DEV=0`.
- `--hwdec=auto-safe` no activa el hardware aquí. Hasta 720p, software; 1080p H.264, `--hwdec=v4l2m2m-copy`. Elegir según resolución y códec.
- Elegir la pista de subtítulos por idioma y nombre ("Español" completo antes que pistas de solo carteles o forzadas).
- Primer arranque de mpv ~10 s (prepara la GPU), luego 2-4 s: tapar con la pantalla "Cargando…".

### Cambio a Raspberry Pi 3 (16-dic-2026)

En la tele, la Pi 2 iba a tirones y con el sonido desfasado en el 1080p, así que se cambia por una Pi 3 (dvdpapa3, 192.168.1.152; Debian 13 de 64 bits, SD de 16 GB, WiFi y cable). Allí, con `--hwdec=v4l2m2m` (SIN `-copy`), los 5 vídeos van con 0 frames perdidos, el sonido sincronizado y un 20-25 % de CPU, incluido el 1080p. `v4l2m2m-copy` desfasaba el sonido 17 s: era la causa del problema en la Pi 2.

Receta: `mpv --vo=gpu --gpu-context=drm --hwdec=v4l2m2m --audio-device=alsa/plughw:CARD=vc4hdmi,DEV=0`

## 4. Fases

Cada fase termina con algo que se puede probar en la tele.

0. **Prueba de vídeo a mano.** Instalar mpv y ffmpeg, copiar 3 o 4 películas reales (AVI y MP4) a un pendrive y reproducirlas desde SSH. Medir uso de CPU y saltos.
1. **Esqueleto de la app.** Pantallas Enchufa → Leyendo → Elige película → Ficha, con teclado. Reproducir con mpv y volver al menú.
2. **Mando de la tele (CEC).** Flechas, OK, Atrás, play/pausa. Encender la tele y cambiar a la entrada de la Pi al arrancar.
3. **Subtítulos grandes.** Tamaño (4 niveles) y fondo oscuro, guardado para siempre. Menú dentro de la película.
4. **Portadas y títulos bonitos** (guessit + TMDB, con caché).
5. **Buscar subtítulos en internet** (OpenSubtitles).
6. **Arranque limpio y automático**: quitar `console=tty1` de `cmdline.txt` (mandarlo a `tty3`) y añadir `quiet loglevel=3 logo.nologo vt.global_cursor_default=0`, `disable_splash=1` en `config.txt`, pantalla "Arrancando…" lo antes posible, y la app como servicio de systemd que se reinicia sola si falla.
7. **Blindaje**: "Seguir viendo" recordado por película, solo lectura de la SD, actualizaciones solo por SSH.
8. **Pruebas finales con el lector de DVD de papá** y envoltorio de regalo.

## 5. Estructura del repo (prevista)

```
app/            código Python de la interfaz
  pantallas/    una por pantalla del prototipo
  medios.py     detección de USB/DVD y lista de vídeos
  reproductor.py control de mpv
  metadatos.py  guessit + TMDB + caché
  subtitulos.py OpenSubtitles
system/         servicio systemd, reglas udev, config de arranque
scripts/        instalar.sh para dejar una Pi lista desde cero
docs/           este plan
```

## 6. Lo que necesitamos de Carlos

- Para la fase 0: un pendrive con 3 o 4 películas reales de los DVD de su padre (mejor las más "raras").
- Para la fase 4: crear una cuenta gratuita en TMDB y pedir una clave de API.
- Para la fase 5: crear una cuenta gratuita en OpenSubtitles.com y una clave de API.
- Opcional: que la Pi acepte una clave SSH de su PC para no usar contraseña.
