"""Drawing helpers. Everything is laid out in 1280x720 design units and scaled
to the real screen, so the prototype's numbers can be used as they are."""

import math

import pygame

from . import estilo as E


def mix(c1, c2, t):
    """Blend two RGB colours (t=0 -> c1, t=1 -> c2)."""
    return tuple(round(a + (b - a) * t) for a, b in zip(c1[:3], c2[:3]))


class Painter:
    def __init__(self, surface):
        self._fonts = {}
        self.set_surface(surface)

    def set_surface(self, surface):
        self.surf = surface
        w, h = surface.get_size()
        self.k = min(w / E.DESIGN_W, h / E.DESIGN_H)
        self.ox = (w - E.DESIGN_W * self.k) / 2
        self.oy = (h - E.DESIGN_H * self.k) / 2
        self._fonts.clear()

    # --- geometry -----------------------------------------------------------
    def s(self, v):
        return max(0, int(round(v * self.k)))

    def pt(self, x, y):
        return (int(round(self.ox + x * self.k)), int(round(self.oy + y * self.k)))

    def rect(self, x, y, w, h):
        x0, y0 = self.pt(x, y)
        x1, y1 = self.pt(x + w, y + h)
        return pygame.Rect(x0, y0, x1 - x0, y1 - y0)

    # --- fonts and text -----------------------------------------------------
    def font(self, size, bold=False):
        key = (self.s(size), bold)
        f = self._fonts.get(key)
        if f is None:
            f = pygame.font.Font(E.FONT_BOLD if bold else E.FONT_REGULAR, max(6, key[0]))
            self._fonts[key] = f
        return f

    def text_width(self, txt, size, bold=False):
        """Width of a line of text, in design units."""
        return self.font(size, bold).size(txt)[0] / self.k

    def wrap(self, txt, size, bold, max_w, max_lines=None):
        """Split text into lines that fit max_w design units; ellipsise the last one."""
        lines = []
        for para in txt.split("\n"):
            words = para.split()
            cur = ""
            for word in words:
                cand = (cur + " " + word).strip()
                if self.text_width(cand, size, bold) <= max_w or not cur:
                    cur = cand
                else:
                    lines.append(cur)
                    cur = word
            lines.append(cur)
        if max_lines and len(lines) > max_lines:
            lines = lines[:max_lines]
            last = lines[-1]
            while last and self.text_width(last + "…", size, bold) > max_w:
                last = last[:-1].rstrip()
            lines[-1] = last + "…"
        return lines

    def text(self, txt, x, y, size, color, bold=False, anchor="topleft"):
        """Draw one line. Returns its width in design units."""
        img = self.font(size, bold).render(txt, True, color[:3])
        if len(color) == 4:
            img.set_alpha(color[3])
        r = img.get_rect()
        setattr(r, anchor, self.pt(x, y))
        self.surf.blit(img, r)
        return r.width / self.k

    def text_block(self, txt, x, y, w, size, color, bold=False, line_h=1.2,
                   align="left", max_lines=None):
        """Draw wrapped text inside a column. Returns the height used."""
        lines = self.wrap(txt, size, bold, w, max_lines)
        step = size * line_h
        for i, line in enumerate(lines):
            ly = y + i * step + (step - size * 1.2) / 2
            if align == "center":
                self.text(line, x + w / 2, ly, size, color, bold, anchor="midtop")
            else:
                self.text(line, x, ly, size, color, bold)
        return len(lines) * step

    def rich_line(self, parts, cx, y, size):
        """One centred line built from (text, colour, bold) pieces."""
        widths = [self.text_width(t, size, b) for t, _, b in parts]
        x = cx - sum(widths) / 2
        for (t, c, b), w in zip(parts, widths):
            self.text(t, x, y, size, c, b)
            x += w

    # --- shapes -------------------------------------------------------------
    def box(self, x, y, w, h, color, radius=0, border=0, border_color=None):
        r = self.rect(x, y, w, h)
        rad = self.s(radius)
        if color is not None:
            if len(color) == 4:
                tmp = pygame.Surface(r.size, pygame.SRCALPHA)
                pygame.draw.rect(tmp, color, tmp.get_rect(), border_radius=rad)
                self.surf.blit(tmp, r.topleft)
            else:
                pygame.draw.rect(self.surf, color, r, border_radius=rad)
        if border and border_color is not None:
            pygame.draw.rect(self.surf, border_color, r, width=max(1, self.s(border)),
                             border_radius=rad)
        return r

    def image(self, path, x, y, w, h, radius=0):
        """Draw a picture cropped to fill the box, with rounded corners. False if unreadable."""
        r = self.rect(x, y, w, h)
        key = (path, r.size, self.s(radius))
        cache = self.__dict__.setdefault("_images", {})
        img = cache.get(key)
        if img is None:
            try:
                src = pygame.image.load(path)
                if pygame.display.get_surface():
                    src = src.convert()
            except (pygame.error, OSError, FileNotFoundError):
                cache[key] = False
                return False
            sw, sh = src.get_size()
            k = max(r.w / sw, r.h / sh)
            scaled = pygame.transform.smoothscale(src, (max(1, round(sw * k)), max(1, round(sh * k))))
            crop = pygame.Rect(0, 0, r.w, r.h)
            crop.center = scaled.get_rect().center
            img = pygame.Surface(r.size, pygame.SRCALPHA)
            img.blit(scaled, (0, 0), crop)
            if radius:
                mask = pygame.Surface(r.size, pygame.SRCALPHA)
                pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(),
                                 border_radius=self.s(radius))
                img.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            if len(cache) > 60:
                cache.clear()
            cache[key] = img
        if img is False:
            return False
        self.surf.blit(img, r.topleft)
        return True

    def fill(self, color):
        self.surf.fill(color)

    def circle(self, cx, cy, radius, color, width=0):
        pygame.draw.circle(self.surf, color, self.pt(cx, cy), self.s(radius),
                           self.s(width) if width else 0)

    def spinner(self, cx, cy, radius, stroke, t):
        """Grey ring with a yellow quarter arc turning once every 1.1 s."""
        self.circle(cx, cy, radius + stroke / 2, E.CARD_FOCUS, width=stroke)
        start = (t / 1.1) * 2 * math.pi
        steps = 90
        for i in range(steps + 1):
            a = start + (math.pi / 2) * i / steps
            px = cx + radius * math.cos(a)
            py = cy + radius * math.sin(a)
            self.circle(px, py, stroke / 2, E.YELLOW)

    def scene(self):
        """The simple night scene the prototype uses as a stand-in for a film."""
        self.box(0, 0, 1280, 720, E.SCENE_SKY)
        self.box(0, 420, 1280, 300, E.SCENE_GROUND)
        self.circle(1040, 150, 60, E.SCENE_MOON)
        self.box(140, 250, 260, 170, E.SCENE_HOUSE)
        self.box(470, 180, 180, 240, E.SCENE_HOUSE)

    def subtitle(self, txt, y_bottom, size, background):
        """Preview of a subtitle line, centred, bottom edge at y_bottom."""
        lines = self.wrap(txt, size, True, 1160)
        step = size * 1.25
        h = len(lines) * step + 12
        top = y_bottom - h
        if background:
            w = max(self.text_width(l, size, True) for l in lines) + 44
            self.box(640 - w / 2, top, w, h, (0, 0, 0, 199), radius=8)
        for i, line in enumerate(lines):
            ly = top + 6 + i * step + (step - size * 1.2) / 2
            # hard black outline so the text reads without the box too
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (0, 3)):
                self.text(line, 640 + dx, ly + dy, size, (0, 0, 0), True, anchor="midtop")
            self.text(line, 640, ly, size, E.TEXT, True, anchor="midtop")
