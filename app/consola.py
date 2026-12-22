"""Keeps the Linux text console off the TV.

Only one program can drive the screen, so there is a gap each time the menus hand it to
mpv and back. In that gap the kernel shows its own console picture (/dev/fb0): kernel
messages and the codes of the keys pressed. Here the console is switched to 'graphics'
mode (it stops drawing) and that picture is replaced by the screen papá should see."""

import atexit
import os
import sys

KDSETMODE, KD_TEXT, KD_GRAPHICS = 0x4B3A, 0, 1


class Console:
    def __init__(self):
        self.fd = None
        if not sys.platform.startswith("linux"):
            return
        try:
            if os.ttyname(0).startswith("/dev/tty") and os.ttyname(0)[8:].isdigit():
                self.fd = 0           # the service runs on tty1; over ssh it is a pts
        except OSError:
            pass
        if self.fd is not None:
            self._quiet_keys()
            self.hold()      # before anything else: "Arrancando…" must stay on screen
            atexit.register(self.release)

    def _quiet_keys(self):
        """No echo of the remote's keys, and Ctrl+C on a keyboard does not kill the app."""
        import termios
        try:
            t = termios.tcgetattr(self.fd)
            self._saved = t[:]
            t[3] &= ~(termios.ECHO | termios.ICANON | termios.ISIG)
            termios.tcsetattr(self.fd, termios.TCSANOW, t)
        except termios.error:
            self._saved = None

    def _mode(self, mode):
        import fcntl
        try:
            fcntl.ioctl(self.fd, KDSETMODE, mode)
        except OSError as e:
            print("console mode:", e, flush=True)

    def hold(self):
        """SDL and mpv may put the console back to text when they close: ask again."""
        if self.fd is not None:
            self._mode(KD_GRAPHICS)

    def release(self):
        import termios
        self._mode(KD_TEXT)
        if self._saved:
            try:
                termios.tcsetattr(self.fd, termios.TCSANOW, self._saved)
            except termios.error:
                pass

    def picture(self, surface):
        """Leave this image on screen while no program owns it."""
        self.hold()
        try:
            base = "/sys/class/graphics/fb0/"
            with open(base + "virtual_size") as f:
                w, h = (int(v) for v in f.read().split(","))
            with open(base + "bits_per_pixel") as f:
                bpp = int(f.read())
            with open(base + "stride") as f:
                stride = int(f.read())
            data = pixels(surface, w, h, bpp, stride)
            with open("/dev/fb0", "r+b", buffering=0) as f:
                f.write(data)
        except (OSError, ValueError) as e:
            print("framebuffer:", e, flush=True)


def pixels(surface, w, h, bpp, stride):
    """The surface as the raw bytes of a w x h framebuffer (RGB565 or XRGB8888)."""
    import pygame
    masks = {16: (0xF800, 0x07E0, 0x001F, 0), 32: (0xFF0000, 0xFF00, 0xFF, 0)}
    if bpp not in masks:
        raise ValueError(f"framebuffer of {bpp} bits")
    out = pygame.Surface((w, h), 0, bpp, masks[bpp])
    if surface.get_size() != (w, h):
        surface = pygame.transform.smoothscale(surface.convert(32) if pygame.display.get_surface()
                                               else surface, (w, h))
    out.blit(surface, (0, 0))
    raw, pitch, row = out.get_buffer().raw, out.get_pitch(), w * bpp // 8
    if pitch == stride:
        return raw
    pad = b"\0" * (stride - row)
    return b"".join(raw[y * pitch:y * pitch + row] + pad for y in range(h))
