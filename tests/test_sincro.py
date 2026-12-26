import os
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

from app import sincro

try:
    import numpy as np
    from app import escucha
except ImportError:
    np = None
from app.pantallas import buscar


class ProgressTest(unittest.TestCase):
    def test_follows_the_pieces(self):
        g = sincro.Progress()
        g.feed("P 50 1\n")
        g.round_at -= 120
        self.assertEqual((g.percent, g.text), (50, "Faltan 2 minutos, más o menos"))
        g.feed("P 100 1\n")
        self.assertEqual((g.percent, g.text), (99, "Casi listo"))
        g.feed("P 0 2\n")
        self.assertEqual((g.percent, g.text), (50, "No lo tengo claro, escucho un poco más"))


class CommandTest(unittest.TestCase):
    def _sync(self, answer):
        with mock.patch.object(sincro, "tool", return_value="python"), \
                mock.patch.object(sincro, "_run_tool", return_value=answer):
            return sincro.sync("peli.mkv", "a.srt", out="b.srt")

    def test_result(self):
        self.assertEqual(self._sync((0, "P 100 1\nR -6.26 0.95904 8.1 0.25\n")),
                         {"path": "b.srt", "offset": -6.26, "scale": 0.95904})

    def test_not_sure(self):
        with self.assertRaises(RuntimeError):
            self._sync((3, "P 100 4\n"))


@unittest.skipIf(np is None, "needs numpy")
class MatchTest(unittest.TestCase):
    def test_a_quarter_is_enough(self):
        r = np.random.default_rng(4)
        true, t = [], 40.0
        while t < 6500:
            d = r.uniform(1, 5)
            true.append((t, t + d))
            t += d + r.exponential(4) + 0.2
        speech = np.zeros(660000, "f4")
        for a, b in true:
            speech[int(a * 100):int(b * 100)] = 1
        heard = np.zeros_like(speech)
        for m in range(0, 110, 4):
            heard[m * 6000:(m + 1) * 6000] = 1
        subs = [((a + 6.26) / 0.95904, (b + 6.26) / 0.95904) for a, b in true]
        (offset, scale, _), accepted = escucha.decide(speech * heard, heard, subs, [])
        self.assertTrue(accepted)
        self.assertAlmostEqual(offset, -6.26, delta=0.1)
        self.assertAlmostEqual(scale, 0.95904, places=4)

        other = [(a, a + 2) for a in np.sort(r.uniform(40, 6500, len(true)))]
        quarters, heard = [], np.zeros_like(speech)
        for which in escucha.ROUNDS:              # never accepted, however much it hears
            for m in range(which, 110, 4):
                heard[m * 6000:(m + 1) * 6000] = 1
            self.assertFalse(escucha.decide(speech * heard, heard, other, quarters)[1])

    def test_moves_and_stretches_the_file(self):
        text = "1\n00:01:40,000 --> 00:01:42,000\nSon las 10:00:00,000\n"
        self.assertEqual(escucha.shift(text, -6, 0.96),
                         "1\n00:01:30,000 --> 00:01:31,920\nSon las 10:00:00,000\n")


class DelaysTest(unittest.TestCase):
    def test_remembered_and_zero_removed(self):
        with tempfile.TemporaryDirectory() as d:
            sincro.Delays(d).set("peli", -1.5)
            self.assertEqual(sincro.Delays(d).get("peli"), -1.5)
            sincro.Delays(d).set("peli", 0)
            self.assertEqual(sincro.Delays(d).data, {})


@unittest.skipUnless(hasattr(os, "killpg"), "needs process groups")
class CancelTest(unittest.TestCase):
    def test_stops_the_program_and_what_it_started(self):
        with tempfile.TemporaryDirectory() as d:
            pid_file = os.path.join(d, "pid")
            g = sincro.Progress()
            ended = []
            t = threading.Thread(target=lambda: ended.append(sincro._run_tool(
                ["sh", "-c", f"sleep 60 & echo $! > {pid_file}; wait"], g)[0]))
            t.start()
            child = ""
            while not child:
                time.sleep(0.01)
                if os.path.exists(pid_file):
                    with open(pid_file) as f:
                        child = f.read().strip()
            g.cancel()
            t.join(5)
            self.assertEqual(len(ended), 1)
            self.assertNotEqual(ended[0], 0)
            for _ in range(100):
                try:
                    with open(f"/proc/{child}/stat") as f:
                        if f.read().split()[2] == "Z":
                            break
                except OSError:
                    break
                time.sleep(0.02)
            else:
                self.fail("the child is still running")

    def test_cancelled_before_it_starts(self):
        g = sincro.Progress()
        g.cancel()
        with self.assertRaises(RuntimeError):
            sincro._run_tool(["sleep", "60"], g)

    def test_one_piece_at_a_time_from_a_disc(self):
        self.assertTrue(sincro.on_disc("/media/dvdpapa/sr0/a.avi"))
        self.assertFalse(sincro.on_disc("/media/dvdpapa/sda1/a.avi"))


class FilmTest(unittest.TestCase):
    def _screen(self):
        from app.pantallas.reproduccion import Reproduccion
        app = types.SimpleNamespace(player=mock.Mock(paused=True, position=5.0, duration=100.0),
                                    settings={"sub_size": 1, "sub_background": True},
                                    delays=mock.Mock(get=lambda k: 0.0))
        s = Reproduccion(app, types.SimpleNamespace(title="P", parts=["x"], filename="x"), None)
        s.mode, s.sync_progress = "adjust", sincro.Progress()
        s.sync_job = types.SimpleNamespace(done=False)
        return s

    def test_ok_or_back_cancels_and_the_film_goes_on(self):
        for key in (buscar.T.OK, buscar.T.BACK):
            s = self._screen()
            s.on_action(buscar.T.LEFT)
            self.assertIsNotNone(s.sync_job)
            s.on_action(key)
            self.assertIsNone(s.sync_job)
            self.assertTrue(s.sync_progress.cancelled)
            s.app.player.set_pause.assert_called_with(False)
            self.assertEqual(s.mode, "adjust")

    def test_leaving_the_film_stops_it(self):
        s = self._screen()
        s.on_leave()
        self.assertTrue(s.sync_progress.cancelled)


class TrackTest(unittest.TestCase):
    def test_picture_subtitles_refused(self):
        with self.assertRaises(ValueError):
            sincro.sync_track("v.mkv", {"codec": "dvd_subtitle", "ff-index": 3})


class _Job:
    def __init__(self, fn, *args):
        self.done, self.error = True, None
        try:
            self.result = fn(*args)
        except Exception as e:      # noqa: BLE001
            self.result, self.error = None, e


class FlowTest(unittest.TestCase):
    def _flow(self, note, sync_ok=True, answer=(buscar.T.OK,), cancel=None):
        app = types.SimpleNamespace(sub_memory=mock.Mock(folder="x"))
        movie = types.SimpleNamespace(title="P", parts=["/v.mkv"], subtitle_files=[], chosen_sub=None)
        client = mock.Mock(available=True)
        client.search.return_value = [{"name": "Español", "note": note}]
        client.download.return_value = "/s/1.srt"

        def fake_sync(video, path, out=None, progress=None):
            if not sync_ok:
                raise RuntimeError("no")
            return {"path": "/s/1.sincro.srt", "offset": -2, "scale": 1}
        with mock.patch.object(buscar.subtitulos, "Client", return_value=client), \
                mock.patch.object(buscar.subtitulos, "Job", _Job), \
                mock.patch.object(buscar.sincro, "available", return_value=True), \
                mock.patch.object(buscar.sincro, "sync", side_effect=fake_sync):
            f = buscar.SearchFlow(app, movie)
            f.update()
            f.on_action(buscar.T.OK)
            f.update()
            if f.state == "asking":
                for key in answer:
                    f.on_action(key)
            if f.state == "syncing":
                if cancel:
                    self.assertIsNone(f.on_action(cancel))
                f.update()
        return f

    def test_other_version_gets_synced(self):
        self.assertEqual(self._flow("Otra versión").finished, "/s/1.sincro.srt")

    def test_can_say_no(self):
        for keys in ((buscar.T.RIGHT, buscar.T.OK), (buscar.T.BACK,)):
            self.assertEqual(self._flow("Otra versión", answer=keys).finished, "/s/1.srt")

    def test_cancelling_keeps_the_download(self):
        for key in (buscar.T.OK, buscar.T.BACK):
            f = self._flow("Otra versión", cancel=key)
            self.assertEqual((f.finished, f.progress.cancelled), ("/s/1.srt", True))

    def test_exact_match_not_touched(self):
        self.assertEqual(self._flow("Encaja con tu archivo").finished, "/s/1.srt")

    def test_failed_sync_keeps_download(self):
        self.assertEqual(self._flow("Otra versión", sync_ok=False).finished, "/s/1.srt")


if __name__ == "__main__":
    unittest.main()
