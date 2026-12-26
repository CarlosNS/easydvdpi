"""Menus drawn on top of the film. mpv owns the picture while a film plays (on the
Pi it even owns the screen), so the in-film menu is sent to mpv as ASS drawing
commands (osd-overlay), laid out in the same 1280x720 units as the rest of the app."""

from . import estilo as E

RES_X, RES_Y = E.DESIGN_W, E.DESIGN_H
FONT = "Atkinson Hyperlegible"


def colour(rgb):
    """RGB tuple -> ASS colour (&HBBGGRR&)."""
    r, g, b = rgb[:3]
    return f"&H{b:02X}{g:02X}{r:02X}&"


def alpha(opacity):
    """0..1 opacity -> ASS alpha (&H00& opaque, &HFF& invisible)."""
    return f"&H{round((1 - opacity) * 255):02X}&"


def escape(text):
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def rounded_rect(x, y, w, h, r):
    """ASS drawing path of a rounded rectangle."""
    r = max(0, min(r, w / 2, h / 2))
    x2, y2 = x + w, y + h
    f = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")
    return (f"m {f(x + r)} {f(y)} l {f(x2 - r)} {f(y)} b {f(x2)} {f(y)} {f(x2)} {f(y)} {f(x2)} {f(y + r)} "
            f"l {f(x2)} {f(y2 - r)} b {f(x2)} {f(y2)} {f(x2)} {f(y2)} {f(x2 - r)} {f(y2)} "
            f"l {f(x + r)} {f(y2)} b {f(x)} {f(y2)} {f(x)} {f(y2)} {f(x)} {f(y2 - r)} "
            f"l {f(x)} {f(y + r)} b {f(x)} {f(y)} {f(x)} {f(y)} {f(x + r)} {f(y)}")


class Scene:
    """Collects ASS events; text() and box() use design units like the pygame Painter."""

    def __init__(self):
        self.events = []

    def box(self, x, y, w, h, rgb, opacity=1.0, radius=0, border=0, border_rgb=None):
        if border and border_rgb is not None:
            self._path(x, y, w, h, radius, border_rgb, 1.0)
            x, y, w, h = x + border, y + border, w - 2 * border, h - 2 * border
            radius = max(0, radius - border)
        self._path(x, y, w, h, radius, rgb, opacity)

    def _path(self, x, y, w, h, radius, rgb, opacity):
        self.events.append(
            f"{{\\an7\\pos(0,0)\\bord0\\shad0\\1c{colour(rgb)}\\1a{alpha(opacity)}\\p1}}"
            + rounded_rect(x, y, w, h, radius) + "{\\p0}")

    def circle(self, cx, cy, r, rgb, opacity=1.0):
        k = r * 0.5523       # four Bézier curves with this handle make a circle
        self.events.append(
            f"{{\\an7\\pos(0,0)\\bord0\\shad0\\1c{colour(rgb)}\\1a{alpha(opacity)}\\p1}}"
            + f"m {cx} {cy - r:.1f} "
            + f"b {cx + k:.1f} {cy - r:.1f} {cx + r:.1f} {cy - k:.1f} {cx + r:.1f} {cy} "
            + f"b {cx + r:.1f} {cy + k:.1f} {cx + k:.1f} {cy + r:.1f} {cx} {cy + r:.1f} "
            + f"b {cx - k:.1f} {cy + r:.1f} {cx - r:.1f} {cy + k:.1f} {cx - r:.1f} {cy} "
            + f"b {cx - r:.1f} {cy - k:.1f} {cx - k:.1f} {cy - r:.1f} {cx} {cy - r:.1f}" + "{\\p0}")

    def text(self, txt, x, y, size, rgb, bold=False, anchor=7, outline=0):
        """anchor: ASS numpad position (7 top-left, 8 top-centre, 4 middle-left, 5 centre…)."""
        bord = f"\\bord{outline}\\3c&H000000&" if outline else "\\bord0"
        self.events.append(
            f"{{\\an{anchor}\\pos({x:.0f},{y:.0f})\\fn{FONT}\\fs{size * fs_per_em(bold):.1f}\\b{1 if bold else 0}"
            f"{bord}\\shad0\\1c{colour(rgb)}\\1a&H00&\\q2}}{escape(txt)}")

    def ass(self):
        return "\n".join(self.events)


_metrics = {}


def _font(bold, size):
    import pygame
    if not pygame.font.get_init():
        pygame.font.init()
    key = (bold, size)
    if key not in _metrics:
        _metrics[key] = pygame.font.Font(E.FONT_BOLD if bold else E.FONT_REGULAR, size)
    return _metrics[key]


def fs_per_em(bold=True):
    """libass sizes fonts by their full line height, CSS (and pygame) by the em.
    This converts, so OSD text matches the size of the menus drawn with pygame."""
    return _font(bold, 1000).get_height() / 1000


def text_width(txt, size, bold=True):
    """Width of text in design units, measured with the same font file."""
    return _font(bold, 100).size(txt)[0] * size / 100
