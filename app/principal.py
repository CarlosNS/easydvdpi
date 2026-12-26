"""The app: window/screen, main loop, media changes and playback."""

import os
import signal
import sys
import time

import pygame

from . import ajustes
from . import estilo as E
from . import medios
from . import teclas as T
from .actualizar import QUIET_S, Updater
from .pantallas.base import draw_help
from .pantallas.espera import Enchufa, Leyendo
from .reproductor import Player, tv_sound_device

FPS_ANIMATED = 30
MEDIA_POLL_S = 1.0
NOTICE_S = 2.8


def _look(screen):
    """What can change on a screen when a key does something (focus, page, text...)."""
    parts = [vars(screen)]
    if hasattr(screen, "flow"):
        parts.append(vars(screen.flow))
    return [{k: v for k, v in p.items() if isinstance(v, (int, str, tuple))} for p in parts]


class App:
    def __init__(self, window=None, size=(1280, 720), folder=None, headless=False):
        """window: True = window (PC), False = full screen on the TV, None = guess."""
        if window is None:
            window = not (sys.platform.startswith("linux")
                          and not os.environ.get("DISPLAY")
                          and not os.environ.get("WAYLAND_DISPLAY"))
        self.window = window
        self.drm = not window and not headless and sys.platform.startswith("linux")
        self.size = size
        self.headless = headless
        if self.drm:
            os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
            # SDL turns "please stop" into a window event, and while a film plays there is
            # no window: switching off then took 90 s. Handle it here instead.
            os.environ["SDL_NO_SIGNAL_HANDLERS"] = "1"
            signal.signal(signal.SIGTERM, self._on_stop_signal)
        if headless:
            os.environ["SDL_VIDEODRIVER"] = "dummy"

        self.settings = ajustes.Settings()
        self.config = ajustes.load_config()
        self.watcher = medios.make_watcher(folder)
        from .metadatos import Library
        try:
            self.library = Library()
        except OSError:
            self.library = None
        from .subtitulos import Memory
        self.sub_memory = Memory()
        from .progreso import Progress
        self.progress = Progress()
        from .sincro import Delays
        self.delays = Delays()
        from . import red
        # the PC (and screenshots) never touch the real network
        self.net = red.make_net(force_fake=headless)
        self.wifi_txt = None
        self._wifi_txt_seen = set()
        self.player = Player(self.settings, self.config, drm=self.drm)
        # Pi: all keys (keyboard and TV remote) come from evdev, in menus and films
        self.evdev = T.EvdevReader() if self.drm else None
        self.cec = None
        if sys.platform.startswith("linux") and not headless:
            from .cec import Cec
            self.cec = Cec()
            if self.cec.available and self.cec.start():
                self.cec.show_me()   # turn the TV on and switch to the Pi
            else:
                self.cec = None

        self.console = None
        if self.drm:
            from .consola import Console
            self.console = Console()
        # not pygame.init(): it also opens a sound output, which only wastes the processor
        # and fills the log with "underrun" (films have mpv for that)
        pygame.font.init()
        self._open_display()
        # The rest can wait until the screen is open: opening it reads a lot from the SD card
        if self.evdev:
            self.evdev.start()
        self.net_monitor = red.Monitor(self.net, on_change=lambda: setattr(self, "dirty", True))
        from .corriente import Monitor as PowerMonitor
        self.power = PowerMonitor(on_change=lambda: setattr(self, "dirty", True))
        self.updater = Updater(self.settings, lambda: self.net_monitor.status["online"],
                               on_change=lambda: setattr(self, "dirty", True))
        self.relaunch = False      # start again (with the new version) after closing
        self.last_key = time.monotonic()
        from .ui import Painter
        self.painter = Painter(self.surface)

        from .sonidos import Sounds
        self.sounds = Sounds(self.settings["menu_sounds"] and not headless,
                             device=tv_sound_device if self.drm else None)
        self.sounds.open()

        self.screen = None
        self.dirty = True
        self.running = True
        self.notice_text = ""
        self.notice_until = 0.0
        self.media_state = None
        self._last_media_poll = -MEDIA_POLL_S
        self.go(Enchufa(self))

    def _on_stop_signal(self, *_):
        if not getattr(self, "running", False):
            raise SystemExit(0)          # still starting, or waiting for the TV
        self.running = False

    # --- display --------------------------------------------------------------
    def _open_display(self):
        if self.window:
            pygame.display.init()
            self.surface = pygame.display.set_mode(self.size, pygame.RESIZABLE)
            pygame.display.set_caption("Reproductor DVD papá")
        else:
            # With the TV unplugged there is no screen to open: wait for it
            # (kmsdrm refuses even to start while no HDMI screen is connected)
            tries = 0
            while True:
                try:
                    pygame.display.init()
                    self.surface = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                    break
                except pygame.error as e:
                    if not tries:
                        print(f"No screen yet ({e}); waiting for the TV…", flush=True)
                    tries += 1
                    pygame.display.quit()
                    time.sleep(0.5 if tries < 10 else 3)
            pygame.mouse.set_visible(False)
        if hasattr(self, "painter"):
            self.painter.set_surface(self.surface)
        self.dirty = True

    def _release_display(self):
        """Pi: let mpv take the screen (only one program can drive it). What was on
        screen stays there meanwhile, instead of the text console."""
        self._screen_size = self.surface.get_size()
        self.console.picture(self.surface)
        pygame.display.quit()
        self.console.hold()
        self.surface = None

    def _cover_gap(self, screen):
        """Pi: draw the next screen where it shows as soon as mpv lets go."""
        if self.surface is not None or not self.console:
            return
        self.painter.set_surface(pygame.Surface(self._screen_size))
        self._paint(screen)
        self.console.picture(self.painter.surf)

    # --- navigation -----------------------------------------------------------
    def go(self, screen):
        if self.screen is not None and self.screen is not screen:
            self.screen.on_leave()
        if self.screen is not None and self.screen.is_playback and not screen.is_playback:
            self.screen.save_progress()
            self._cover_gap(screen)
            self.player.stop()
            if self.console:
                self.console.hold()
            self._after_playback()
        self.screen = screen
        screen.on_enter()
        self.dirty = True

    def notice(self, text):
        self.notice_text = text
        self.notice_until = time.monotonic() + NOTICE_S
        self.dirty = True

    def play(self, movie, back_to, resume=None):
        from .pantallas.reproduccion import Reproduccion
        if not self.player.available:
            self.notice("Falta el programa mpv")
            return
        wid = None
        if not self.drm and not self.headless:
            wid = pygame.display.get_wm_info().get("window")
            if self.window is False:
                wid = None
        screen = Reproduccion(self, movie, back_to)
        self.sounds.play("ok")
        # draw "Cargando…" once before mpv covers it
        self.screen = screen
        self.render()
        self.sounds.close()
        if self.drm:
            self._release_display()
        if self.cec:
            self.cec.show_me()
        start_at, part = (resume["pos"], resume["part"]) if resume else (0, 0)
        from .progreso import film_key
        delay = self.delays.get(film_key(movie))
        if not self.player.start(movie, wid=wid, start_at=start_at, part=part, sub_delay=delay):
            self._after_playback()
            self.screen = back_to
            self.notice("No se ha podido abrir la película")
            return

    def stop_playback(self):
        if self.screen and self.screen.is_playback:
            self.go(self.screen.back_to)

    def power_off(self):
        from .pantallas.apagar import power_off
        return not self.headless and power_off()

    def restart(self):
        """Close and start again; lanzador.py picks the version to use."""
        self.relaunch = True
        self.running = False

    def _update(self, now):
        quiet = self.screen is not None and self.screen.quiet
        self.updater.tick(now, quiet)
        if self.updater.ready and quiet and now - self.last_key > QUIET_S:
            from .pantallas.actualizaciones import Actualizando
            self.go(Actualizando(self, self.screen))

    def _after_playback(self):
        self.sounds.open()
        if self.surface is None:
            self._open_display()

    # --- media ----------------------------------------------------------------
    def _poll_media(self, now):
        if now - self._last_media_poll < MEDIA_POLL_S:
            return
        self._last_media_poll = now
        if self.screen is not None and self.screen.keeps_screen:
            return
        state, data = self.watcher.poll()
        key = (state, data.id if isinstance(data, medios.Source) else data)
        if key == self.media_state:
            return
        self.media_state = key
        if state in ("ready", "detecting") and self.cec:
            self.cec.show_me()   # something went in: bring the TV to the Pi
        if state == "ready":
            self._check_wifi_txt(data.path)
            self.go(Leyendo(self, data))
        elif state == "detecting":
            self.go(Leyendo(self, None, kind=data))
        elif state == "nodisc":
            self.go(Enchufa(self, "nodisc"))
        else:
            self.go(Enchufa(self, "none"))

    def _check_wifi_txt(self, root):
        """A stick with wifi.txt: save its networks, from any screen, once per file."""
        from . import red
        from .pantallas.internet import WifiTxt
        path = red.find_wifi_txt(root)
        if not path:
            return
        try:
            st = os.stat(path)
            key = (path, st.st_size, int(st.st_mtime))
        except OSError:
            return
        if key not in self._wifi_txt_seen and self.wifi_txt is None:
            self._wifi_txt_seen.add(key)
            self.wifi_txt = WifiTxt(self, path)

    # --- loop -----------------------------------------------------------------
    def handle_action(self, action):
        screen = self.screen
        self.last_key = time.monotonic()
        if not screen:
            return
        before = _look(screen)
        screen.on_action(action)
        if screen.is_playback or self.screen.is_playback:
            return               # the film has the sound output; play() did its own "ok"
        if self.screen is not screen or _look(screen) != before:   # silent if nothing happened
            self.sounds.play({T.OK: "ok", T.BACK: "back"}.get(action, "move"))

    def _handle_event(self, ev):
        if ev.type == pygame.QUIT:
            self.running = False
        elif ev.type == pygame.VIDEORESIZE and self.window:
            self.surface = pygame.display.get_surface()
            self.painter.set_surface(self.surface)
            self.dirty = True
        elif ev.type in (pygame.WINDOWEXPOSED, pygame.VIDEOEXPOSE):
            self.dirty = True
        elif ev.type == pygame.KEYDOWN:
            mods = pygame.key.get_mods()
            if ev.key == pygame.K_q and mods & pygame.KMOD_CTRL:
                self.running = False
            elif ev.key == pygame.K_F4 and hasattr(self.net, "toggle"):   # PC: fake internet on/off
                self.net.toggle()
                self.net_monitor.refresh()
            elif ev.key == pygame.K_F5 and not self.power.available:   # PC: fake low power
                self.power.toggle_fake()
            elif ev.key in (pygame.K_F2, pygame.K_F3) and isinstance(self.watcher, medios.FolderWatcher):
                self.watcher.plug(ev.key == pygame.K_F2)
                self._last_media_poll = -MEDIA_POLL_S
            elif not self.evdev:   # on the Pi the same key also arrives via evdev
                action = T.from_pygame(ev)
                if action:
                    self.handle_action(action)

    def tick(self, dt):
        now = time.monotonic()
        self._poll_media(now)
        if self.player.running and self.player.poll() == "ended":
            self.stop_playback()
        if self.evdev:
            for a in self.evdev.actions():
                self.handle_action(a)
        if self.cec:
            self._cec_actions()
        if self.wifi_txt:
            msg = self.wifi_txt.poll()
            if msg:
                self.wifi_txt = None
                self.notice(msg)
        if self.screen:
            self.screen.update(dt)
        self._update(now)
        if self.notice_text and now >= self.notice_until:
            self.notice_text = ""
            self.dirty = True

    def _key_answered(self):
        """Logs keys that took long to show on screen (slow remote, busy Pi...)."""
        ev = self.evdev
        if ev and ev.pressed_at is not None and ev.q.empty() and not self.dirty:
            late = time.time() - ev.pressed_at
            ev.pressed_at = None
            if late > 0.25:
                print(f"Slow key: {late * 1000:.0f} ms on {type(self.screen).__name__}", flush=True)

    def _cec_actions(self):
        from .cec import DECK_PLAY, DECK_STILL, DECK_STOP
        playing = self.screen is not None and self.screen.is_playback and self.player.running
        for a in self.cec.pending_actions():
            if not playing:
                continue
            if a in ("standby", "pause"):      # TV switched off: do not lose the film
                self.player.set_pause(True)
            elif a == "play":
                self.player.set_pause(False)
            elif a == "stop":
                self.stop_playback()
                playing = False
        if not playing:
            self.cec.set_deck(DECK_STOP)
        else:
            self.cec.set_deck(DECK_STILL if self.player.paused else DECK_PLAY)

    def render(self):
        if self.surface is None:
            return
        self._paint(self.screen)
        if not self.headless:
            pygame.display.flip()
        self.dirty = False

    def _paint(self, screen):
        p = self.painter
        p.fill(E.BG)
        screen.draw(p)
        if screen.ok_help or screen.help_parts:
            draw_help(p, screen)
        if self.notice_text:
            w = p.text_width(self.notice_text, 34, True) + 68
            p.box(1240 - w, 34, w, 34 * 1.2 + 40, E.YELLOW, radius=16)
            p.text(self.notice_text, 1240 - w / 2, 34 + (34 * 1.2 + 40) / 2, 34,
                   E.ON_YELLOW, bold=True, anchor="center")

    def run(self):
        clock = pygame.time.Clock()
        last = time.monotonic()
        started = False
        while self.running:
            if self.surface is not None:
                for ev in pygame.event.get():
                    self._handle_event(ev)
            now = time.monotonic()
            self.tick(now - last)
            last = now
            if self.surface is not None and (self.dirty or self.screen.animated) \
                    and not (self.screen.is_playback and self.player.running):
                self.render()
                if not started and self.drm:
                    started = True      # on Linux this clock starts with the Raspberry
                    print(f"First screen {time.monotonic():.1f} s after switching on", flush=True)
            self._key_answered()
            fps = FPS_ANIMATED if (self.screen.animated or self.dirty) else 10
            if self.evdev:
                # Pi: wait for the next frame, but a key wakes us straight away
                rest = 1 / fps - (time.monotonic() - now)
                if rest > 0:
                    self.evdev.wake.wait(rest)
                self.evdev.wake.clear()
            else:
                clock.tick(fps)
        if self.screen is not None and self.screen.is_playback:
            self.screen.save_progress()
        self.screen.on_leave()
        self.player.stop()
        self.sounds.close()
        if self.relaunch and self.console and self.surface is not None:
            self._release_display()      # "Actualizando…" stays on the TV until it is back
        pygame.quit()
