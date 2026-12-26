"""Common parts of every screen."""

from .. import estilo as E


class Screen:
    # Help bar at the bottom: None, or the text after "OK"
    ok_help = None
    # ...and what "Atrás" does there
    back_help = "volver"
    # Screens with another set of keys give the whole bar: [(key, what it does)]
    help_parts = None
    # True: plugging or unplugging things does not take papá away from here
    keeps_screen = False
    # True while something moves on screen (spinner, bar), so it is redrawn every frame
    animated = False
    # True where changing version by itself does not get in the way (app/actualizar.py)
    quiet = False
    # True for the playback screen (the video covers or replaces the window)
    is_playback = False

    def __init__(self, app):
        self.app = app

    def on_enter(self):
        pass

    def on_leave(self):
        """Another screen takes its place, whatever the reason (also a stick pulled out)."""

    def on_action(self, action):
        pass

    def update(self, dt):
        pass

    def draw(self, p):
        pass


def draw_help(p, screen):
    """Bottom bar: 'Flechas elegir · OK … · Atrás volver' (same as the prototype)."""
    keys = screen.help_parts or [("Flechas", "elegir"), ("OK", screen.ok_help),
                                 ("Atrás", screen.back_help)]
    p.box(0, 646, 1280, 74, E.HELP_BG)
    parts = []
    for key, what in keys:
        parts += [(("        " if parts else "") + key, E.YELLOW, True),
                  (" " + what, E.HELP_TEXT, False)]
    p.rich_line(parts, 640, 683 - 17, 28)


def button_colours(focused):
    """(background, text, ring) of a menu button, as in the prototype."""
    if focused:
        return E.YELLOW, E.ON_YELLOW, E.TEXT
    return E.BUTTON, E.TEXT, None


def draw_cover(p, movie, x, y, w, h, title_size, year_size, radius):
    """Real cover from TMDB when there is one, else a coloured card with the title."""
    if movie.poster and p.image(movie.poster, x, y, w, h, radius):
        return
    p.box(x, y, w, h, E.COVER_COLOURS[movie.colour_index], radius=radius)
    pad = w * 0.08
    p.text_block(movie.title.upper(), x + pad, y + pad, w - 2 * pad, title_size, E.TEXT,
                 bold=True, line_h=1.15, max_lines=6)
    if movie.year:
        p.text(movie.year, x + pad, y + h - pad - year_size * 1.2, year_size,
               (255, 255, 255, 217))
