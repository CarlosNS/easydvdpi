"""The summary button and the switch-off question."""

import types
import unittest
from unittest import mock

import pygame

from app import teclas as T
from app.pantallas import apagar
from app.pantallas.ficha import Ficha
from app.pantallas.lista import Lista
from app.pantallas.sinopsis import Sinopsis
from app.ui import Painter


def app():
    a = mock.Mock(library=None)
    a.progress.get = lambda m: None
    a.power.low = False
    a.go = lambda s: setattr(a, "screen", s)
    return a


def movie(text="Un resumen."):
    return types.SimpleNamespace(title="P", year="1963", duration_text="1 h", overview=text,
                                 probed=True)


class SummaryTest(unittest.TestCase):
    def test_button_only_with_a_summary(self):
        ids = lambda m: [i for i, _ in Ficha(app(), None, m).buttons()]
        self.assertEqual(ids(movie()), ["play", "plot", "size", "search", "back"])
        self.assertNotIn("plot", ids(movie("")))

    def test_choice_survives_a_late_summary(self):
        m = movie("")
        f = Ficha(app(), None, m)
        f.buttons()
        f.focus = 1                       # subtitle size
        m.overview = "Ya ha llegado"
        self.assertEqual(f.buttons()[f.focus][0], "size")

    def test_long_text_loses_nothing(self):
        pygame.init()
        words = " ".join(f"palabra{i}" for i in range(400))
        s = Sinopsis(app(), None, movie(words))
        p = Painter(pygame.Surface((1280, 720)))
        shown = []
        real = p.text
        p.text = lambda t, *a, **k: (shown.append(t), real(t, *a, **k))[1]
        s.draw(p)
        for _ in range(s.pages - 1):
            s.on_action(T.DOWN)
            s.draw(p)
        self.assertGreater(s.pages, 1)
        self.assertEqual([w for t in shown for w in t.split() if w.startswith("palabra")],
                         words.split())


class SwitchOffTest(unittest.TestCase):
    def test_back_asks_and_a_stray_ok_stays(self):
        a = app()
        lista = Lista(a, None, [movie()])
        lista.on_action(T.BACK)
        self.assertIsInstance(a.screen, apagar.Apagar)
        a.screen.on_action(T.OK)
        self.assertIs(a.screen, lista)

    def test_yes_switches_off_once(self):
        a = app()
        s = apagar.Apagar(a, None)
        s.on_action(T.RIGHT)
        s.on_action(T.OK)
        a.screen.update(0)
        a.power_off.assert_not_called()   # time to read the message
        a.screen.at = 0
        a.screen.update(0)
        a.screen.update(0)
        a.power_off.assert_called_once()

    def test_says_so_when_refused(self):
        a = app()
        a.power_off.return_value = False
        s = apagar.Apagando(a, "lista")
        s.at = 0
        s.update(0)
        self.assertEqual(a.screen, "lista")
        a.notice.assert_called_once()


if __name__ == "__main__":
    unittest.main()
