"""Keys -> actions. The app only knows six actions, so the keyboard (tests) and the
TV remote over CEC (papá) work the same way."""

import queue
import threading

import pygame

UP, DOWN, LEFT, RIGHT, OK, BACK, PLAYPAUSE = "up", "down", "left", "right", "ok", "back", "playpause"

PYGAME_KEYS = {
    pygame.K_UP: UP, pygame.K_DOWN: DOWN, pygame.K_LEFT: LEFT, pygame.K_RIGHT: RIGHT,
    pygame.K_RETURN: OK, pygame.K_KP_ENTER: OK, pygame.K_SPACE: OK,
    pygame.K_ESCAPE: BACK, pygame.K_BACKSPACE: BACK,
    pygame.K_p: PLAYPAUSE,
}
for _name in ("K_AUDIOPLAY", "K_AUDIOSTOP", "K_AC_BACK"):
    if hasattr(pygame, _name):
        PYGAME_KEYS[getattr(pygame, _name)] = {"K_AUDIOPLAY": PLAYPAUSE, "K_AUDIOSTOP": BACK,
                                               "K_AC_BACK": BACK}[_name]


def from_pygame(event):
    return PYGAME_KEYS.get(event.key)


# Linux input key names (also what the kernel CEC driver sends for the TV remote)
EVDEV_KEYS = {
    "KEY_UP": UP, "KEY_DOWN": DOWN, "KEY_LEFT": LEFT, "KEY_RIGHT": RIGHT,
    "KEY_ENTER": OK, "KEY_KPENTER": OK, "KEY_OK": OK, "KEY_SELECT": OK, "KEY_SPACE": OK,
    "KEY_ESC": BACK, "KEY_BACKSPACE": BACK, "KEY_BACK": BACK, "KEY_EXIT": BACK,
    "KEY_STOP": BACK, "KEY_PLAYPAUSE": PLAYPAUSE, "KEY_PLAY": PLAYPAUSE,
    "KEY_PAUSE": PLAYPAUSE, "KEY_P": PLAYPAUSE, "KEY_STOPCD": BACK,
    "KEY_FASTFORWARD": RIGHT, "KEY_REWIND": LEFT,
}


REPEATABLE = {UP, DOWN, LEFT, RIGHT}


class EvdevReader:
    """Pi: reads keys straight from /dev/input: keyboards and the TV remote, which the
    kernel CEC driver exposes as an input device ("vc4-hdmi-0"). Used for all input on
    the Pi, so it keeps working while mpv owns the screen."""

    RESCAN_S = 5

    def __init__(self):
        self.q = queue.Queue()
        self._thread = None
        self.wake = threading.Event()   # a key came: the main loop stops waiting at once
        self.pressed_at = None          # when the oldest unanswered key came (time.time())

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def actions(self):
        out = []
        while not self.q.empty():
            out.append(self.q.get_nowait())
        return out

    def _run(self):
        try:
            import evdev
            from select import select
        except ImportError:
            return
        import time
        fds, last_scan = {}, 0.0
        while True:
            now = time.monotonic()
            if now - last_scan > self.RESCAN_S:   # pick up keyboards plugged in later
                last_scan = now
                known = {d.path for d in fds.values()}
                for path in evdev.list_devices():
                    if path in known:
                        continue
                    try:
                        d = evdev.InputDevice(path)
                        if evdev.ecodes.EV_KEY in d.capabilities():
                            fds[d.fd] = d
                        else:
                            d.close()
                    except OSError:
                        pass
            if not fds:
                time.sleep(1)
                continue
            r, _, _ = select(list(fds), [], [], 0.5)
            for fd in r:
                try:
                    events = list(fds[fd].read())
                except OSError:
                    fds.pop(fd).close()
                    continue
                for ev in events:
                    if ev.type != evdev.ecodes.EV_KEY or ev.value == 0:
                        continue
                    name = evdev.ecodes.KEY.get(ev.code)
                    for n in (name if isinstance(name, list) else [name]):
                        action = EVDEV_KEYS.get(n)
                        if action and (ev.value == 1 or action in REPEATABLE):
                            if self.pressed_at is None:
                                self.pressed_at = ev.timestamp()
                            self.q.put(action)
                            self.wake.set()
                            break
