"""Updates: which version starts, when it is due, and installing one from a fake GitHub."""

import io
import os
import tarfile
import tempfile
import time
import types
import unittest
from datetime import datetime
from unittest import mock

import lanzador
from app import actualizar as A
from app import teclas as T
from app.pantallas.actualizaciones import Actualizaciones, Actualizando


def make_version(folder, number):
    os.makedirs(os.path.join(folder, "app"))
    with open(os.path.join(folder, "VERSION"), "w") as f:
        f.write(number + "\n")
    with open(os.path.join(folder, "app", "__main__.py"), "w") as f:
        f.write("pass\n")


class LauncherTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.data, self.base = d.name, os.path.join(d.name, "base")
        make_version(self.base, "1.1")

    def add(self, number, running="1.1", works=False):
        s = lanzador.State(self.data)
        make_version(s.dir(number), number)
        s.activate(number, running)
        if works:
            s.confirm(number)

    def start(self):
        return os.path.basename(lanzador.State(self.data).choose(self.base))

    def test_nothing_installed(self):
        self.assertEqual(self.start(), "base")

    def test_broken_version_goes_back_for_good(self):
        self.add("1.2", works=True)
        self.add("1.3", running="1.2")
        self.assertEqual([self.start() for _ in range(4)], ["1.3", "1.3", "1.2", "1.2"])
        self.assertEqual(lanzador.State(self.data).v["malas"], ["1.3"])

    def test_first_update_broken_goes_back_to_the_installed_one(self):
        self.add("1.2")
        self.assertEqual([self.start() for _ in range(4)], ["1.2", "1.2", "base", "base"])

    def test_working_version_stays(self):
        self.add("1.2")
        for _ in range(8):
            self.assertEqual(self.start(), "1.2")
            lanzador.State(self.data).confirm("1.2")

    def test_the_old_one_does_not_confirm_the_new_one(self):
        self.add("1.2")
        lanzador.State(self.data).confirm("1.1")
        self.assertFalse(lanzador.State(self.data).v["confirmada"])

    def test_damaged_files(self):
        self.add("1.2", works=True)
        s = lanzador.State(self.data)
        open(os.path.join(s.dir("1.2"), "app", "__main__.py"), "w").close()     # emptied
        self.assertEqual(self.start(), "base")
        with open(s.path, "w") as f:
            f.write("\0\0\0")
        self.assertEqual(self.start(), "base")

    def test_newer_one_installed_by_hand_wins(self):
        self.add("1.2", works=True)
        with open(os.path.join(self.base, "VERSION"), "w") as f:
            f.write("1.10")
        self.assertEqual(self.start(), "base")


class WhenTest(unittest.TestCase):
    def test_last_slot(self):
        sat = datetime(2026, 12, 26, 22, 14)
        self.assertEqual(A.last_slot(sat, 0, 4), datetime(2026, 12, 26, 4))
        self.assertEqual(A.last_slot(sat, 0, 23), datetime(2026, 12, 25, 23))
        self.assertEqual(A.last_slot(sat, 6, 4), datetime(2026, 12, 26, 4))
        self.assertEqual(A.last_slot(sat, 6, 23), datetime(2026, 12, 19, 23))
        self.assertEqual(A.last_slot(sat, 7, 4), datetime(2026, 12, 20, 4))


def settings(**kw):
    return dict({"update_auto": True, "update_day": 0, "update_hour": 4, "update_last": 0}, **kw)


class UpdaterTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for p in (mock.patch.dict(os.environ, DVDPAPA_LANZADOR="x", DVDPAPA_DATOS=d.name),
                  mock.patch.object(A, "fetch_latest", lambda: "9.0"),
                  mock.patch.object(A, "CLOCK_FILE", "/")):
            p.start()
            self.addCleanup(p.stop)
        self.installed = []
        p = mock.patch.object(A, "install", lambda v, *a: self.installed.append(v) or v)
        p.start()
        self.addCleanup(p.stop)

    def run_for(self, up, quiet=True, seconds=60):
        now = up.started
        for _ in range(seconds):
            now += 1
            up.tick(now, quiet)
            while up.job and not up.job.done:
                time.sleep(0.001)

    def test_installs_when_due_and_only_once(self):
        s = settings()
        up = A.Updater(s, lambda: True)
        self.run_for(up)
        self.assertEqual((self.installed, up.ready), (["9.0"], "9.0"))
        self.assertGreater(s["update_last"], 0)
        self.assertFalse(up.due())

    def test_not_before_its_time(self):
        up = A.Updater(settings(update_last=time.time()), lambda: True)
        self.run_for(up)
        self.assertEqual((self.installed, up.available), ([], "9.0"))
        self.assertFalse(up.show_chip)

    def test_by_hand_only_tells(self):
        up = A.Updater(settings(update_auto=False), lambda: True)
        self.run_for(up)
        self.assertEqual(self.installed, [])
        self.assertTrue(up.show_chip)

    def test_never_during_a_film_or_without_internet(self):
        for quiet, online in ((False, True), (True, False)):
            up = A.Updater(settings(), lambda: online)
            self.run_for(up, quiet)
            self.assertIsNone(up.latest)

    def test_bad_version_not_tried_again(self):
        s = lanzador.State(os.environ["DVDPAPA_DATOS"])
        s.v["malas"] = ["9.0"]
        s.save()
        up = A.Updater(settings(), lambda: True)
        self.run_for(up)
        self.assertEqual((self.installed, up.available), ([], None))

    def test_no_answer_waits_and_keeps_the_slot(self):
        s = settings()
        up = A.Updater(s, lambda: True)
        with mock.patch.object(A, "fetch_latest", side_effect=OSError):
            self.run_for(up)
        self.assertEqual(s["update_last"], 0)
        self.assertGreater(up.next_check, up.started + 600)

    def test_pressing_update_while_it_was_only_checking(self):
        up = A.Updater(settings(update_auto=False), lambda: True)
        up.check()
        up.check(install=True)
        self.run_for(up, seconds=3)
        self.assertEqual(self.installed, ["9.0"])


class InstallTest(unittest.TestCase):
    def _github(self, number, extra=None):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w:gz") as t:
            for name, text in {"VERSION": number, "app/__main__.py": "pass", **(extra or {})}.items():
                info = tarfile.TarInfo("easydvdpi-abc/" + name)
                info.size = len(text)
                t.addfile(info, io.BytesIO(text.encode()))
        return lambda url: io.BytesIO(raw.getvalue())

    def _install(self, data, *github, wanted="1.2", test=None):
        with mock.patch.object(A, "_open", self._github(*github)), \
                mock.patch.object(A, "self_test", test or (lambda folder: None)):
            return A.install(wanted, "1.1", data)

    def test_installs_and_cleans_old_ones(self):
        with tempfile.TemporaryDirectory() as d:
            s = lanzador.State(d)
            make_version(s.dir("1.0"), "1.0")
            make_version(s.dir("1.1"), "1.1")
            self.assertEqual(self._install(d, "1.2"), "1.2")
            s = lanzador.State(d)
            self.assertEqual((s.v["actual"], s.v["anterior"]), ("1.2", "1.1"))
            self.assertEqual(sorted(os.listdir(s.folder)), ["1.1", "1.2", "estado.json"])

    def test_nothing_changes_if_it_is_not_right(self):
        def fails(folder):
            raise RuntimeError
        for args, kw in ((("1.1",), {}), (("1.2",), {"test": fails}),
                         (("1.2", {"../../../x": "bad"}), {})):
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(Exception):
                    self._install(d, *args, **kw)
                self.assertEqual(os.listdir(os.path.join(d, "versiones")), [])


class ScreenTest(unittest.TestCase):
    def _app(self, **kw):
        a = mock.Mock(settings=settings(**kw))
        a.go = lambda s: setattr(a, "screen", s)
        a.updater = mock.Mock(doing=None, ready=None, available=None, error="")
        a.updater.set_schedule = lambda **v: a.settings.update(v)
        return a

    def test_choosing_day_and_hour(self):
        a = self._app()
        s = Actualizaciones(a, None)
        for key in (T.DOWN, T.DOWN, T.LEFT, T.DOWN, T.RIGHT, T.RIGHT):
            s.on_action(key)
        self.assertEqual((a.settings["update_day"], a.settings["update_hour"]), (7, 6))
        s.on_action(T.UP)
        s.on_action(T.UP)
        s.on_action(T.OK)
        self.assertEqual((a.settings["update_auto"], s.rows()), (False, ["now", "auto", "back"]))

    def test_restarts_only_when_ready(self):
        a = self._app()
        a.updater.doing = "installing"
        s = Actualizando(a, "lista")
        s.update(0)
        a.restart.assert_not_called()
        a.updater.doing, a.updater.ready = None, "1.2"
        s.update(0)
        s.at = 0
        s.update(0)
        a.restart.assert_called_once()

    def test_goes_back_if_it_fails(self):
        a = self._app()
        a.updater.error = "x"
        Actualizando(a, "lista").update(0)
        self.assertEqual(a.screen, "lista")


if __name__ == "__main__":
    unittest.main()
