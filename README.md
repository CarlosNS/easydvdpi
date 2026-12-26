# easydvdpi: reproductor de películas para papá

Una Raspberry Pi conectada a la tele que lee las películas (AVI, MP4, MKV…) de un lector de DVD USB o de una memoria USB y las enseña con menús grandes y fáciles de leer. Se maneja con el mando de la tele (CEC) o con un teclado.

Plan completo y decisiones: [docs/plan.md](docs/plan.md).

## Probarlo en el PC (ventana y teclado)

```
python -m venv .venv
.venv\Scripts\python -m pip install pygame-ce guessit
.venv\Scripts\python -m app --carpeta "D:\una carpeta con películas"
```

- **F2** simula enchufar la memoria USB con esa carpeta y **F3** simula quitarla.
- **F4** simula tener o no internet y **F5** simula que a la Raspberry le falta corriente.
- Sin `--carpeta`, la app detecta las memorias USB y lectores de DVD de verdad del PC.
- Teclas: flechas para elegir, **Intro** = OK, **Esc** o **Retroceso** = Atrás. **Ctrl+Q** cierra.
- Para ver las películas en el PC hace falta [mpv](https://mpv.io) en el PATH (o su ruta en `.datos/config.json` como `{"mpv": "C:/ruta/mpv.exe"}`). Los menús funcionan sin él.

## En la Raspberry Pi

```
sh scripts/instalar.sh     # paquetes, montaje automático de USB/DVD y permisos
python3 -m app             # a pantalla completa en la tele
```

### Actualizaciones

El reproductor mira si hay una versión nueva en este repositorio y se la instala. Se elige
cuándo en «Actualizaciones» (dentro del aviso de internet, arriba a la derecha): solo, a un
día y una hora, o cuando se pida. Si a su hora está apagado, lo hace al volver a encenderlo.
Nunca durante una película.

- **Publicar una versión:** subir el número de `VERSION` en la rama principal. Sin ese
  cambio, lo que se suba al repositorio no llega a la Raspberry.
- Antes de usarla se prueba en la propia Raspberry. Si luego no arranca dos veces seguidas,
  vuelve sola a la anterior y no la reintenta: hay que publicar otro número.
- Se guardan en `versiones/`, dentro de la carpeta de datos. La instalada a mano no se toca
  y es la última red de seguridad (`lanzador.py`).
- Solo se actualiza la app. Los cambios de `system/`, de `lanzador.py` o de paquetes hay que
  instalarlos a mano.

En una Raspberry con el reproductor de antes de la versión 1.1 (o para poner a mano la
publicada), por ssh:

```
curl -fsSL https://raw.githubusercontent.com/CarlosNS/easydvdpi/HEAD/scripts/poner_version.sh | sh
```

## Portadas y títulos (TMDB)

Hace falta una clave gratuita de [TMDB](https://www.themoviedb.org/settings/api). Se escribe una vez, oculta, y se guarda solo en la carpeta de datos (nunca en el repositorio):

```
python3 -m app.clave
```

Para buscar subtítulos en internet, lo mismo con OpenSubtitles (clave de API gratuita en opensubtitles.com; el usuario y la contraseña son opcionales y dan más descargas al día):

```
python3 -m app.clave opensubtitles
```

### Subtítulos desfasados

Si las frases salen antes o después de que hablen, en el menú de la película está
«Ajustar subtítulos»: «Antes» / «Después» (0,1 s cada vez) o «Sincronizar solo», que
escucha trozos de la película en la propia Raspberry y los encaja (con un disco tarda más;
se puede cancelar con OK o Atrás). Al bajar de internet unos
que no son de esa copia exacta, pregunta si los ajusta. La idea viene de
[ffsubsync](https://github.com/smacke/ffsubsync).

### Internet

Arriba a la derecha de la lista se ve si hay internet. Para cambiar la wifi: flecha arriba hasta ese aviso y OK (en la pantalla «Enchufa…», OK directamente). Se puede hacer con el móvil (dos códigos QR), con el mando (teclado en pantalla) o con un pendrive que tenga un `wifi.txt`:

```
red: NombreDeLaWifi
contraseña: la clave

red: Otra wifi
contraseña: otra clave
```

Con cable de red no hace falta nada. Las redes se quedan guardadas en NetworkManager.

Sin claves o sin internet, la app sigue funcionando con los nombres limpios y portadas de color.

## Herramientas de prueba

- `python scripts/capturas.py CARPETA [--tam 1920x1080]`: recorre las pantallas sin monitor y guarda una captura de cada una.
- `python3 scripts/prueba_mpv.py VIDEO`: comprueba el control de mpv (pausa, saltos, subtítulos) sin pantalla.

## Licencia

Código: MIT. La letra Atkinson Hyperlegible es del Braille Institute, con licencia SIL OFL 1.1 (ver `app/fuentes/LICENCIA-fuente.txt`).
