"""Moving the film from the timeline of the in-film menu."""

import types
import unittest
from unittest import mock

import pygame

from app import consola, reproductor
from app import teclas as T
from app.pantallas import reproduccion as R


class SeekTest(unittest.TestCase):
    def setUp(self):
        self.player = mock.Mock(paused=False, position=600.0, duration=6000.0, part=0,
                                has_spanish_subs=True)
        app = types.SimpleNamespace(player=self.player, progress=mock.Mock(),
                                    settings={"sub_size": 1, "sub_background": True},
                                    delays=mock.Mock(get=lambda k: 0.0))
        self.s = R.Reproduccion(app, types.SimpleNamespace(title="P", parts=["x"], filename="x"), None)

    def test_right_opens_the_bar_without_moving(self):
        self.s.on_action(T.RIGHT)
        self.assertTrue(self.s.on_bar)
        self.assertIsNone(self.s.seek_target)

    def test_presses_add_up_and_jump_once(self):
        for _ in range(3):
            self.s.on_action(T.RIGHT)
        self.assertEqual(self.s.seek_target, 660.0)
        self.player.seek_to.assert_not_called()
        self.s.seek_key -= 1
        self.s.update(0.1)
        self.player.seek_to.assert_called_once_with(660.0)

    def test_stays_inside_the_film(self):
        self.s.on_action(T.LEFT)
        for _ in range(40):
            self.s.on_action(T.LEFT)
        self.assertEqual(self.s.seek_target, 0.0)
        for _ in range(60):
            self.s.on_action(T.RIGHT)
        self.assertEqual(self.s.seek_target, 5990.0)

    def test_down_goes_to_the_buttons(self):
        self.s.on_action(T.OK)
        self.s.on_action(T.UP)
        self.assertTrue(self.s.on_bar)
        self.s.on_action(T.DOWN)
        self.s.on_action(T.RIGHT)
        self.assertEqual((self.s.on_bar, self.s.focus, self.s.seek_target), (False, 1, None))


class ScreenGapTest(unittest.TestCase):
    def test_framebuffer_bytes(self):
        surf = pygame.Surface((4, 2), 0, 32)
        surf.fill((255, 0, 0))
        self.assertEqual(consola.pixels(surf, 4, 2, 16, 8), b"\x00\xf8" * 8)
        self.assertEqual(consola.pixels(surf, 4, 2, 16, 12), (b"\x00\xf8" * 4 + b"\0" * 4) * 2)


class SoundCardTest(unittest.TestCase):
    def test_pi3_has_no_number(self):
        with mock.patch("builtins.open", mock.mock_open(read_data=" 1 [vc4hdmi        ]: x")):
            self.assertEqual(reproductor._connected_hdmi_card(), "vc4hdmi")


if __name__ == "__main__":
    unittest.main()
