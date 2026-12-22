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

### Cambio a Raspberry Pi 4 (20-dic-2026)

Se pasa a una Pi 4 Model B de 4 GB (`dvdpapa`, 192.168.1.151 por WiFi; Raspberry Pi OS Lite trixie de 64 bits). La app usa por defecto decodificación por software (`--hwdec=no`), que fue lo que dio imagen real en la Pi 3 (según la nota de Obsidian, `v4l2m2m` dejaba la tele en negro aunque mpv dijera 0 frames perdidos). Se vuelve a comprobar en la tele cuando llegue el adaptador micro-HDMI. En la Pi 4 el sonido HDMI es `vc4hdmi0` o `vc4hdmi1` según el puerto: la app elige el que tenga la tele enchufada.

### Fase 1 (20-dic-2026): hecha a falta de la tele

- App en `app/`: pantallas Enchufa (y «Mete un disco» / «No he encontrado películas»), Leyendo, Elige una película (3x2, baja por filas si hay más), Ficha y Tamaño de la letra (4 tamaños y fondo oscuro, guardado en `ajustes.json`). Reproducción con mpv: OK pausa, izquierda/derecha saltan 10/30 s, arriba/abajo enseñan el tiempo, Atrás vuelve a la ficha.
- Diseño en unidades de 1280x720 escaladas a la pantalla real (en la tele, 1920x1080).
- Nombres limpios con guessit y reglas propias (une cd1/cd2, quita «sample» y webs del nombre). Duración y pistas de subtítulos con ffprobe.
- Montaje automático en solo lectura con la regla udev `system/99-dvdpapa-montaje.rules` (systemd-mount en `/media/dvdpapa/<dispositivo>`), instalada con `scripts/instalar.sh`.
- Probado: capturas en el PC y en la Pi (1920x1080), control de mpv en la Pi sin pantalla (`scripts/prueba_mpv.py`, 10/10) y detección de una memoria simulada. **Sin probar**: vídeo en la tele, mpv dentro de la ventana del PC (no hay mpv instalado en el PC), teclas durante la película en la Pi y la regla udev con un pendrive real.

### Fase 2 (20-dic-2026): preparada a falta de la tele

- `app/cec.py`: al arrancar registra la Pi en los dos HDMI como reproductor «Peliculas» (`cec-ctl --playback`, con paso de teclas del mando activado) y, cuando hay tele, manda «Image View On» + «Active Source» para encenderla y cambiar a la entrada de la Pi. Lo repite al meter un disco o una memoria y al empezar una película.
- Un hilo contesta a la tele lo que LG (SimpLink) y Samsung (Anynet+) suelen pedir antes de mandar teclas: nombre, estado de encendido («encendido»), menú («activo»), estado de reproducción y fuente activa. Si la tele se apaga, la película se pone en pausa; Play/Pausa/Stop del mando también funcionan si la tele los manda como órdenes de reproducción.
- Las teclas del mando llegan como un teclado más (dispositivo `vc4-hdmi-0`). En la Pi toda la entrada (teclado y mando) se lee con evdev, también durante la película.
- Probado sin tele: 14 pruebas de los mensajes CEC, configuración real del adaptador (`cec-ctl` muestra «Peliculas», Playback, RC passthrough) y teclas de un mando simulado (arriba, OK, Exit = Atrás, Play/Pausa). **Sin probar**: todo con la tele de verdad (LG C4 de Carlos y Samsung de sus padres).

### Fase 3 (20-dic-2026): hecha a falta de la tele

- Menú dentro de la película dibujado por mpv encima del vídeo (`osd-overlay` con ASS, en las mismas unidades 1280x720; `app/osd.py`), con la misma letra y tamaños que los menús de pygame. Barra inferior con título, progreso y tiempo, y los botones Pausa/Seguir, Tamaño de letra, Buscar subtítulos y Salir. Se esconde sola a los 10 s. «En pausa» arriba mientras está pausada.
- Cambio respecto al prototipo: Atrás durante la película abre el menú con «Salir» marcado, en vez de salir directamente (un toque sin querer no saca a papá de la película). OK, flechas, Play/Pausa como en el prototipo.
- Tamaño de letra dentro de la película: pausa el vídeo, cambia los subtítulos de verdad al momento y vuelve a como estaba. Los subtítulos suben mientras el menú está abierto para no quedar tapados.
- Pistas: audio en español si lo hay; con audio en español solo subtítulos forzados/carteles; con audio en otro idioma, subtítulos completos en español (España antes que Latino, el .srt de al lado antes que los de dentro). Si no hay subtítulos en español, avisa.
- Probado sin tele: capturas del menú con libass (la misma librería que mpv), 21 pruebas automáticas y mpv real en la Pi (elige la pista «Completos» y no «Forzados», acepta el menú y los cambios de estilo sin errores). **Sin probar**: verlo en la tele.

### Fase 4 (20-dic-2026): hecha, falta la clave de TMDB

- `app/metadatos.py`: busca cada película en TMDB en español (con año y, si no sale, sin año), elige el resultado por parecido del título (también el original) y el año, y baja la portada (w500). Todo queda en caché en `metadatos/` de la carpeta de datos: lo que ya se conoce sale desde el primer momento, y lo que no se encontró se vuelve a buscar a los 7 días. Sin internet deja de intentarlo tras dos fallos.
- La lista y la ficha muestran la portada de verdad recortada con esquinas redondeadas; si no hay, la tarjeta de color de siempre. El orden de la lista no cambia al llegar los títulos (para que no se mueva el foco).
- La clave la escribe Carlos con `python3 -m app.clave` (entrada oculta, `config.json` con permisos 600).
- Probado: 9 pruebas con TMDB simulado (remakes por año, título original, tildes, caché, fallos) y capturas con portadas de prueba. La Pi llega a TMDB (responde 401 sin clave). **Sin probar**: búsquedas reales con la clave.

### Fase 5 (20-dic-2026): hecha, falta la clave de OpenSubtitles

- `app/subtitulos.py` (API REST v1 de opensubtitles.com): busca en español primero por la huella del archivo (coincidencia exacta con la copia de papá), luego por el id de TMDB o por título y año. Ordena: «Encaja con tu archivo» primero, España antes que Latinoamérica, y los más descargados. Baja en .srt.
- Pantalla «Subtítulos para «…»» como en el prototipo, desde la ficha (pygame) y desde el menú de la película (dibujada por mpv; pausa mientras tanto y los pone al momento con `sub-add`).
- Lo bajado se guarda en `subtitulos/` de la carpeta de datos y se recuerda por película (nombre + tamaño): la próxima vez salen solos y ganan a cualquier otra pista.
- Mensajes claros sin internet, sin resultados o al llegar al límite diario de descargas.
- La clave (y opcionalmente usuario y contraseña, para más descargas al día) la escribe Carlos con `python3 -m app.clave opensubtitles`.
- Probado: 10 pruebas nuevas (huella, orden, flujo completo, errores, prioridad del subtítulo bajado), 40 en total, en el PC y en la Pi. La Pi llega a la API. Con la clave real (20-dic): búsqueda de Casablanca (4 resultados en español), inicio de sesión y descarga de un .srt completo, OK. **Sin probar**: en la tele con una película de verdad (huella exacta).

### Seguir viendo (20-dic-2026, adelantado de la fase 7 a petición de Carlos)

- `app/progreso.py`: guarda por dónde va cada película (nombre + tamaño del archivo) cada 15 s y al salir, en `progreso.json`. Umbral: menos de 3 min vistos no cuenta (falso arranque); a menos de 3 min o del 5 % del final cuenta como terminada y se olvida.
- Lista: «Quedan 1 h 12 min» en amarillo y una barrita de lo visto sobre la portada. Ficha: «Seguir viendo (desde 30:17)», que arranca mpv en ese punto (y en la parte correcta si la película va en dos archivos).
- Ficha con película empezada: «Seguir viendo (desde…)» y «Ver desde el principio» (este borra el punto guardado).
- Probado: 6 pruebas nuevas (46 en total), reanudar en mpv real en la Pi (pide 12 s, empieza en 12,0 s), capturas. Sin probar en la tele.

### Propuesta: configuración del wifi (20-dic-2026, sin implementar, pendiente de OK)

- Las películas no necesitan internet; sin red solo faltan portadas nuevas y buscar subtítulos. Por eso perder el wifi no debe bloquear nada: aviso discreto y poco más.
- Capa 1: Carlos deja guardadas varias redes (su casa, la de sus padres, el móvil compartiendo datos). NetworkManager (activo en la Pi, Trixie) salta sola a la que haya.
- Capa 2 (la principal): pantalla «Conectar a internet» en la tele. La Pi crea su propia red «Peliculas-Configurar» y enseña dos QR: uno para unirse a esa red y otro para abrir una página en el móvil, con las redes que ve y una casilla para la contraseña (estilo Marea Solsticial). Se escribe en el móvil, no con el mando.
- Capa 3 (plan B): archivo `wifi.txt` (nombre y contraseña) en un pendrive; al meterlo, la Pi lo lee, se conecta y lo dice en pantalla.
- Decidido con Carlos (20-dic): indicador «Sin internet» que no bloquea, redes guardadas, pendrive con `wifi.txt`, asistente con el móvil **y además** teclado en pantalla con el mando. Sin Tailscale (la Pi ya tiene su gestión remota). Prototipo en el lienzo del prototipo: artboards «Conectar a internet» y «Página que se abre en el móvil».
- Por qué no escribir con el mando: contraseñas largas con un teclado en pantalla son un suplicio para alguien que ve mal.

### Conectar a internet (20-dic-2026): hecho, falta probar el cambio de red real

- `app/red.py`: NetworkManager por nmcli (estado y si es cable o wifi, redes guardadas por su nombre real, buscar redes, conectar, guardar, red propia «Peliculas-Configurar» con contraseña de 8 cifras nueva cada vez). En el PC, red simulada (F4 enciende/apaga internet).
- `app/web_wifi.py`: página del móvil (servidor solo mientras está abierta la pantalla, escuchando en 10.42.0.1:8080, la red propia de la Pi).
- `app/pantallas/internet.py`: indicador (lista: flecha arriba; «Enchufa…»: OK), menú, redes + teclado en pantalla, móvil con 2 QR, pendrive, conectando y resultado. `wifi.txt` se aplica desde cualquier pantalla al meter el pendrive.
- `system/50-dvdpapa-red.rules` (polkit): el usuario del grupo netdev gestiona la red sin contraseña. Instalada en la Pi.
- Probado: 9 pruebas nuevas (55 en total) en PC y Pi; en la Pi, estado real, redes guardadas y búsqueda de redes con nmcli. Con la Pi por cable (20-dic): red del móvil creada (10.42.0.1), página servida y contraseña recibida, vuelta sola a su wifi en 12 s, clave mala rechazada sin tocar las guardadas, conectar a la guardada y guardar desde wifi.txt: todo OK. **Sin probar**: un móvil de verdad escaneando los QR, y las pantallas en la tele.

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

## Ajuste automático de subtítulos (20-dic)

- **Cómo**: ffsubsync (MIT) detecta en el audio cuándo se habla (detector de voz WebRTC, sin reconocimiento de voz ni internet) y desplaza/estira el subtítulo para que encaje. Corrige retraso fijo y el desfase 25 / 23,976 fps. Va en su propio entorno: `~/.local/share/dvdpapa/sync-venv` (lo crea `instalar.sh`).
- **Automático**: al bajar un subtítulo «Otra versión» se ajusta solo («Ajustándolos a tu película…») y se guarda la copia `*.sincro.srt`. Si falla, se usa tal cual.
- **Manual**: en el menú de la película, «Ajustar subtítulos»: Antes (0,1 s) / Sincronizar solo / Después (0,1 s) (una décima; se recuerda por película en `retrasos.json`). Los subtítulos de imagen (DVD/PGS) solo admiten Antes / Después.
- **Medido en la Pi 4** (pendrive de Carlos): 46 min → 9 s; 1 h 50 min → 67 s. Desfase artificial de +3,5 s → detectado −3,50 s. Subtítulo real de La pantera rosa bajado de OpenSubtitles: −6,26 s y velocidad 0,959 (el típico 25→23,976).
- **Sin probar**: verlo en la tele con la película y mpv de verdad.

## Prueba con el pendrive real de Carlos (20-dic)

5 de 5 películas con título y portada correctos (El cuento de las comadrejas, El jardín de las palabras, El secreto de los McCann, La pantera rosa, Titán A.E.). Para «El Jardín de las Palabras ClubAnimeHD (1)» hizo falta un reintento quitando palabras del final (`fallback_titles`, como mucho 3 preguntas más a TMDB). `scripts/capturas.py --carpeta RUTA` hace las capturas con una carpeta real.

## Fase 6: arranque limpio y automático (20-dic)

- `system/dvdpapa.service`: la app como servicio de systemd con sesión de verdad en tty1 (`PAMName=login`, `TTYPath=/dev/tty1`), sin esperar a la red, `Restart=always`. Sustituye a `getty@tty1` (deshabilitado; las demás consolas siguen).
- `scripts/arranque_limpio.sh` (y `deshacer`): mensajes del kernel a tty3, `quiet loglevel=1 logo.nologo vt.global_cursor_default=0 consoleblank=0`, `disable_splash=1`, y cloud-init desactivado (solo sirve en el primer arranque y costaba ~13 s). Guarda copia en `*.antes-dvdpapa`.
- `instalar.sh` lo hace todo.
- Sin tele conectada, kmsdrm no arranca ni siquiera `display.init()`: la app ahora espera dentro del bucle y abre la pantalla cuando aparece la tele.
- **Medido en la Pi**: arranque de 57 s a **10,7 s** (la app en marcha a los 10 s). Matarla con `kill -9`: vuelve sola en 2 s. Esperando a la tele gasta ~2 % de CPU. SSH, wifi y cable siguen bien.
- **Sin probar**: lo que se ve en la tele durante el arranque (debería ser negro hasta que salga la app) y que se enganche al enchufar la tele en caliente.

## Aviso de poca corriente (20-dic)

- `app/corriente.py`: lee la alarma de bajo voltaje del kernel (`hwmon rpi_volt/in0_lcrit_alarm`, si no `vcgencmd get_throttled`) cada 5 s. El aviso sale solo si se ve **2 veces**, y se quita solo a los 10 min del último. En el PC no hay sensor: F5 lo simula.
- En la lista, pastilla «Poca corriente» a la izquierda de la de internet (Arriba y luego Izquierda); OK abre la pantalla que explica qué hacer (cargador original y corriente aparte para el lector).
- Probado: a tope de CPU + lectura del pendrive durante 1 min con su cargador oficial (el negro): sin bajones, 43 °C. **Sin probar**: con el lector de DVD girando, y un bajón de verdad.

## Primera prueba en la tele: Pi 3 + LG C4 (21-dic)

Carlos pasó la SD de la Pi 4 a una Pi 3 B mientras llega el adaptador. Funcionan la imagen, el mando de la tele y los subtítulos. Lo que falló y su arreglo:

- **Sin sonido**: la salida HDMI se llama `vc4hdmi` en la Pi 3 y `vc4hdmi0/1` en la Pi 4. Ahora se mira en `/proc/asound/cards`, en cada película.
- **Terminal al entrar y salir de una película**: hueco entre SDL y mpv, que no pueden compartir pantalla. `app/consola.py` pone tty1 en modo gráfico, quita el eco de teclas y deja en `/dev/fb0` la pantalla que toca («Cargando…» o la ficha). `loglevel=1` en el arranque.
- **Ajuste de subtítulos sin progreso**: barra, porcentaje y tiempo que falta (se lee la barra de ffsubsync). En la Pi 3 tarda unos 3-4 min.
- **Mover la película**: Izquierda / Derecha abren la barra de tiempo (o Arriba desde el menú). 30 s por pulsación; muchas seguidas, 1 y 5 min. Salta al soltar.
- **Apagado de 90 s con una película puesta** (visto al probar): SDL se quedaba la señal de parada. Ahora ~1 s, y guarda por dónde iba.
- **Apagar**: «Atrás» en la lista (o en «Enchufa…») pregunta y apaga con `systemctl poweroff`. Permiso en `system/50-dvdpapa-apagar.rules` (polkit). `app/pantallas/apagar.py`.
- **Sinopsis**: botón en la ficha si TMDB da resumen; pantalla completa, por páginas si no cabe. `app/pantallas/sinopsis.py`.
- **Ajuste de subtítulos propio (`app/escucha.py`)** en lugar de ffsubsync: oye 1 minuto de cada 4 repartidos por toda la película y compara solo lo que ha oído; si no destaca claramente, oye más cuartos hasta que dos coincidan por separado (0 de 40 subtítulos ajenos aceptados). Pi 3: La pantera rosa 49 s (ffsubsync entera, 3 min 14 s) y Titán A.E., con mucho ruido, 1 min 46 s; ambos a 0,1 s de ffsubsync. El modo por trozos de ffsubsync falló (−34,8 s en vez de −6,3). Usar solo el canal central en 5.1 apenas mejoraba: descartado.
- **Pregunta antes de ajustar** al descargar «Otra versión»; si encaja con el archivo, no pregunta.
- **Menú sin sonido propio**: `pygame.init()` abría la salida de auriculares y llenaba el registro de «underrun». Ahora solo se inicia la fuente y la pantalla.
- **Wifi**: los cortes vistos desde el PC (11:18 y 11:43) son la Pi saltando entre dos puntos de acceso con el mismo nombre; no es la corriente.
- El kernel de la Pi 3 avisó 2 veces de bajo voltaje.
- **«Arrancando…»**: imagen ya preparada por tamaño de pantalla (`app/arranque.py` → `/usr/local/lib/dvdpapa`), que udev copia a `/dev/fb0` en cuanto hay pantalla (`system/98-dvdpapa-arranque.rules`, `pantalla-arranque.sh`). En la Pi 3 sale a los ~12-15 s.
- **Menú a los 21 s en la Pi 3 (antes 31)**: el servicio ya no abre sesión PAM (esperaba a la red a través de `systemd-user-sessions`), le bastan los grupos; `dvdpapa-precarga.service` va leyendo Mesa/LLVM; guessit se carga al usarse. La app apunta en el registro «First screen N s after switching on».
- **`kernel.printk`**: `98-rpi.conf` volvía a poner 3 y el aviso de voltaje salía en la tele; `/etc/sysctl.d/99-dvdpapa.conf` lo deja en 1.
- **Internet al arrancar**: «Buscando internet…» (hasta 40 s) y «Conectando a internet…» antes de decir «Sin internet».
- **Soniditos del menú** (`app/sonidos.py`): moverse, aceptar y volver, hechos con una fórmula (sin archivos). Callan si la tecla no hace nada y durante las películas. La salida HDMI solo admite un programa: la app la suelta antes de abrir mpv y la recupera al volver. Se quitan con `"menu_sounds": false` en `ajustes.json`.
- **Pi 4 con tele 4K**: mpv cogía 4096x2160 a 30 Hz y perdía fotogramas (9114 en La pantera rosa, procesador al 27 %: la pega era dibujar a 4K). `arranque_limpio.sh` añade `video=HDMI-A-1/2:1920x1080@60` al cmdline, que vale para la imagen de arranque, el menú y mpv.
- mpv no hace caso del `video=` del arranque: lleva `--drm-mode=1920x1080@60`. Aun a 1080p, El jardín de las palabras (1080p) perdía ~77 imágenes cada 30 s por el escalado de calidad; con `--profile=fast` y `--hwdec=no`, 0 perdidas en las tres películas de prueba (Pi 4). Decodificar con el chip (v4l2m2m, drm-copy) no ayudaba.
- **Idioma del audio**: botón «Idioma audio» en el menú de la película, solo si hay más de una pista. OK pasa a la siguiente y los subtítulos acompañan (audio en otro idioma → subtítulos en español; en español → fuera). Nombre: título de la pista, o su etiqueta de idioma si el título es genérico («Track 1», «AC3 5.1»), o «Pista N». Probado con mpv real en la Pi 4 (El jardín de las palabras).
- **Prueba de wifi desde cero (22-12)**: el móvil (Android) se unió a la red de la Pi pero la página no cargó: Android ve que esa wifi no tiene internet y manda la página por los datos móviles. Arreglo: portal cautivo (`dnsmasq-shared.d/dvdpapa.conf` responde todo con 10.42.0.1 y la página va en el puerto 80, con `AmbientCapabilities=CAP_NET_BIND_SERVICE`); el móvil la abre sola como «iniciar sesión en la red». Falta probarlo con el móvil.
- **Teclado**: las flechas dan la vuelta de un extremo a otro; doble MAYÚS (en 0,8 s) las fija. El bucle principal despierta en cuanto llega una tecla (antes esperaba hasta 100 ms) y deja «Slow key» en el registro si una tecla tarda más de 250 ms.
- **Conectar tras la página del móvil** fallaba: `nmcli device wifi connect` necesita la red en un escaneo reciente y justo después de la red del móvil no hay ninguno («key-mgmt: property is missing» con una red ya guardada). Ahora con contraseña se guarda el perfil (wpa-psk) y se hace `connection up`; además la red del móvil se apaga del todo antes de conectar.
- **Nombre en la tele**: CEC se llama «DVD papa» (CEC solo admite ASCII). El LG pone «PC» porque el driver vc4 manda un InfoFrame SPD fijo de tipo «PC» (no configurable); se puede renombrar la entrada en la tele.
