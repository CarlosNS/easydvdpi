"""'Seguir viendo' memory. Run: python -m unittest discover tests"""

import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import progreso  # noqa: E402


def movie(parts=1):
    d = tempfile.mkdtemp()
    paths = []
    for i in range(parts):
        p = os.path.join(d, f"peli.cd{i + 1}.avi")
        with open(p, "wb") as f:
            f.write(b"x" * 100)
        paths.append(p)
    return types.SimpleNamespace(parts=paths, filename=os.path.basename(paths[0]))


class TestProgress(unittest.TestCase):
    def setUp(self):
        self.p = progreso.Progress(tempfile.mkdtemp())

    def test_false_start_not_kept(self):
        m = movie()
        self.p.record(m, 0, 60, 6000)
        self.assertIsNone(self.p.get(m))

    def test_middle_is_kept_and_survives_restart(self):
        m = movie()
        self.p.record(m, 0, 2537, 6120)
        r = self.p.get(m)
        self.assertEqual((r["pos"], r["left"], r["total"]), (2537, 3583, 6120))
        again = progreso.Progress(os.path.dirname(self.p.path))
        self.assertEqual(again.get(m)["pos"], 2537)

    def test_finished_is_forgotten(self):
        m = movie()
        self.p.record(m, 0, 3000, 6000)
        self.p.record(m, 0, 5950, 6000)
        self.assertIsNone(self.p.get(m))

    def test_two_parts(self):
        m = movie(2)
        self.p.record(m, 1, 600, 3600)          # 10 min into the second half
        r = self.p.get(m)
        self.assertEqual((r["part"], r["left"]), (1, 3000))

    def test_forget(self):
        m = movie()
        self.p.record(m, 0, 2000, 6000)
        self.p.forget(m)
        self.assertIsNone(progreso.Progress(os.path.dirname(self.p.path)).get(m))

    def test_text(self):
        self.assertEqual(progreso.left_text(4320), "Quedan 1 h 12 min")
        self.assertEqual(progreso.left_text(3600), "Quedan 1 h")
        self.assertEqual(progreso.left_text(400), "Quedan 7 min")


if __name__ == "__main__":
    unittest.main()
