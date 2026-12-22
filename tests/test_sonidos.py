"""Which key makes which sound, and that films get the sound output for themselves."""

import types
import unittest
from unittest import mock

from app import sonidos
from app import teclas as T
from app.principal import App


def press(action, on_action, playback=False):
    screen = types.SimpleNamespace(focus=0, is_playback=playback)
    screen.on_action = lambda a: on_action(app, screen)
    app = types.SimpleNamespace(screen=screen, sounds=mock.Mock())
    App.handle_action(app, action)
    return [c.args[0] for c in app.sounds.play.call_args_list]


def move(app, screen):
    screen.focus += 1


def leave(app, screen):
    app.screen = types.SimpleNamespace(is_playback=False)


class KeySoundTest(unittest.TestCase):
    def test_each_key(self):
        self.assertEqual(press(T.DOWN, move), ["move"])
        self.assertEqual(press(T.OK, leave), ["ok"])
        self.assertEqual(press(T.BACK, leave), ["back"])

    def test_silent_when_nothing_happens(self):
        for a in (T.DOWN, T.OK, T.BACK):
            self.assertEqual(press(a, lambda app, s: None), [])

    def test_silent_in_films(self):
        self.assertEqual(press(T.DOWN, move, playback=True), [])
        self.assertEqual(press(T.BACK, leave, playback=True), [])

    def test_inner_flow_counts(self):
        def answer(app, screen):
            screen.flow.ask_focus = 1
        screen = types.SimpleNamespace(is_playback=False, flow=types.SimpleNamespace(ask_focus=0))
        app = types.SimpleNamespace(screen=screen, sounds=mock.Mock())
        screen.on_action = lambda a: answer(app, screen)
        App.handle_action(app, T.RIGHT)
        app.sounds.play.assert_called_once_with("move")


class SoundTest(unittest.TestCase):
    def test_samples_are_short_quiet_and_end_in_silence(self):
        import array
        for notes in sonidos.SOUNDS.values():
            data = array.array("h", sonidos.samples(notes))
            self.assertLess(len(data) / 2 / sonidos.RATE, 0.2)
            self.assertLess(max(map(abs, data)), 32767 * 0.35)
            self.assertGreater(max(map(abs, data)), 2000)
            self.assertEqual(data[-1], 0)

    def test_close_frees_the_output(self):
        with mock.patch.object(sonidos.pygame, "mixer") as mixer:
            mixer.get_busy.return_value = False
            s = sonidos.Sounds()
            s._wanted = True
            s._open()
            self.assertTrue(s._ready)
            s.close()
            mixer.quit.assert_called_once()
            s._open()                       # a late background opening must not take it back
            self.assertFalse(s._ready)

    def test_no_output_is_not_an_error(self):
        with mock.patch.object(sonidos.pygame, "mixer") as mixer, mock.patch("builtins.print"):
            mixer.init.side_effect = sonidos.pygame.error("no device")
            s = sonidos.Sounds()
            s._wanted = True
            s._open()
            s.play("ok")
