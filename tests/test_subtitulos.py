"""OpenSubtitles search flow with a fake network. Run: python -m unittest discover tests"""

import os
import struct
import sys
import tempfile
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DVDPAPA_DATOS", tempfile.mkdtemp(prefix="dvdpapa-test-"))

from app import subtitulos, teclas as T  # noqa: E402
from app.pantallas.buscar import SearchFlow  # noqa: E402
from app.reproductor import Player  # noqa: E402


def res(fid, lang="es", match=False, downloads=0):
    return {"attributes": {"language": lang, "moviehash_match": match, "download_count": downloads,
                           "files": [{"file_id": fid}]}}


class TestHash(unittest.TestCase):
    def test_hash_formula(self):
        path = os.path.join(tempfile.mkdtemp(), "v.avi")
        data = bytes(range(256)) * 1024   # 256 KiB
        with open(path, "wb") as f:
            f.write(data)
        expected = len(data)
        for chunk in (data[:65536], data[-65536:]):
            for (v,) in struct.iter_unpack("<Q", chunk):
                expected = (expected + v) & 0xFFFFFFFFFFFFFFFF
        self.assertEqual(subtitulos.movie_hash(path), f"{expected:016x}")

    def test_tiny_file_has_no_hash(self):
        path = os.path.join(tempfile.mkdtemp(), "v.avi")
        open(path, "wb").close()
        self.assertIsNone(subtitulos.movie_hash(path))


class TestRank(unittest.TestCase):
    def test_exact_match_then_spain_then_downloads(self):
        out = subtitulos.rank([res(1, "ea", downloads=900), res(2, "es", downloads=50),
                               res(3, "ea", match=True), res(4, "es", downloads=500)])
        self.assertEqual([r["file_id"] for r in out], [3, 4, 2, 1])
        self.assertEqual(out[0]["note"], "Encaja con tu archivo")
        self.assertEqual(out[0]["name"], "Español (Latinoamérica)")
        self.assertEqual(out[1]["name"], "Español (España)")

    def test_duplicates_removed(self):
        self.assertEqual(len(subtitulos.rank([res(1), res(1)])), 1)


class FakeClient:
    available = True

    def __init__(self, results=None, error=None):
        self.results, self.error = results or [], error

    def search(self, movie):
        if self.error:
            raise self.error
        return self.results

    def download(self, choice, folder):
        path = os.path.join(folder, f"{choice['file_id']}.srt")
        with open(path, "w") as f:
            f.write("1\n00:00:01,000 --> 00:00:02,000\nHola\n")
        return path


def flow_with(client):
    folder = tempfile.mkdtemp()
    memory = types.SimpleNamespace(folder=folder, saved={}, set=lambda m, p: memory.saved.update({m.title: p}))
    app = types.SimpleNamespace(sub_memory=memory)
    movie = types.SimpleNamespace(title="Casablanca", year="1942", subtitle_files=[], chosen_sub=None,
                                  parts=["/x.avi"], filename="x.avi")
    original = subtitulos.Client
    subtitulos.Client = lambda: client
    try:
        f = SearchFlow(app, movie)
    finally:
        subtitulos.Client = original
    return f, movie, memory


def wait(flow):
    for _ in range(100):
        flow.update()
        if not flow.job:
            return
        time.sleep(0.01)


class TestFlow(unittest.TestCase):
    def test_search_choose_download(self):
        f, movie, memory = flow_with(FakeClient([{"file_id": 7, "name": "Español (España)", "note": ""},
                                                 {"file_id": 8, "name": "Español", "note": ""}]))
        wait(f)
        self.assertEqual(f.state, "results")
        f.on_action(T.DOWN)
        f.on_action(T.OK)
        wait(f)
        self.assertTrue(f.finished.endswith("8.srt"))
        self.assertEqual(movie.chosen_sub, f.finished)
        self.assertIn(f.finished, movie.subtitle_files)
        self.assertEqual(memory.saved["Casablanca"], f.finished)

    def test_nothing_found(self):
        f, _, _ = flow_with(FakeClient([]))
        wait(f)
        self.assertEqual(f.state, "message")
        self.assertIn("No he encontrado", f.message)

    def test_no_internet(self):
        f, _, _ = flow_with(FakeClient(error=subtitulos.NoInternet()))
        wait(f)
        self.assertIn("internet", f.message)

    def test_daily_limit(self):
        f, _, _ = flow_with(FakeClient(error=subtitulos.LimitReached()))
        wait(f)
        self.assertIn("mañana", f.message)

    def test_back_cancels(self):
        f, _, _ = flow_with(FakeClient([]))
        self.assertEqual(f.on_action(T.BACK), "close")


class TestChosenSubWins(unittest.TestCase):
    def test_downloaded_file_selected_even_with_spanish_audio(self):
        settings = {"sub_size": 2, "sub_background": True}
        p = Player(settings, {"mpv": "mpv"})
        sent = []
        p._send = lambda *cmd, callback=None: sent.append(cmd)
        p._chosen_sub = "/datos/subtitulos/8.srt"
        p._on_tracks([{"type": "audio", "id": 1, "lang": "spa"},
                      {"type": "sub", "id": 3, "external": True,
                       "external-filename": "/datos/subtitulos/8.srt"}])
        self.assertIn(("set_property", "sid", 3), sent)


if __name__ == "__main__":
    unittest.main()
