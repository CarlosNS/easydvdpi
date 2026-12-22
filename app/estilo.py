"""Visual constants copied from the approved prototype (1280x720 design units)."""

import os

DESIGN_W, DESIGN_H = 1280, 720

BG = (0x0E, 0x11, 0x16)          # screen background
TEXT = (0xFF, 0xFF, 0xFF)
TEXT_SOFT = (0xD5, 0xDA, 0xE1)   # secondary text
TEXT_MUTED = (0x9A, 0xA3, 0xAF)  # small print
YELLOW = (0xFF, 0xD2, 0x3F)      # focus colour
ON_YELLOW = (0x0E, 0x11, 0x16)   # text on yellow
BUTTON = (0x1E, 0x25, 0x30)      # unfocused button
CARD_FOCUS = (0x2A, 0x32, 0x40)  # focused movie card / empty bar
HELP_BG = (0x16, 0x1B, 0x23)
HELP_TEXT = (0xE6, 0xE9, 0xEE)
PANEL = (8, 10, 14, 240)         # translucent dark panel over the video

# Fake film scene used behind the subtitle-size preview
SCENE_SKY = (0x1B, 0x26, 0x38)
SCENE_GROUND = (0x22, 0x2C, 0x3B)
SCENE_MOON = (0xE8, 0xDF, 0xC4)
SCENE_HOUSE = (0x14, 0x1C, 0x29)

# Placeholder cover colours, picked by title until real covers exist (phase 4)
COVER_COLOURS = [
    (0x6E, 0x4A, 0x2E), (0x8A, 0x2B, 0x2B), (0x93, 0x62, 0x1F),
    (0x2E, 0x5A, 0x4D), (0x34, 0x49, 0x7A), (0x5A, 0x3D, 0x6B),
]

FONTS_DIR = os.path.join(os.path.dirname(__file__), "fuentes")
FONT_REGULAR = os.path.join(FONTS_DIR, "AtkinsonHyperlegible-Regular.otf")
FONT_BOLD = os.path.join(FONTS_DIR, "AtkinsonHyperlegible-Bold.otf")

# Subtitle sizes: name and height in design pixels (same four as the prototype)
SUB_SIZES = [("Pequeña", 34), ("Mediana", 46), ("Grande", 60), ("Muy grande", 78)]
