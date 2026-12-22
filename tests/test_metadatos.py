"""TMDB matching and cache, with a fake network. Run: python -m unittest discover tests"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import medios, metadatos  # noqa: E402


class FakeHttp:
    def __init__(self, results, details=None):
        self.results = results          # {(query, year): [results]}
        self.details = details or {}
        self.calls = []

    def json(self, path, **params):
        self.calls.append((path, params))
        if path == "/search/movie":
            return {"results": self.results.get((params["query"], params.get("year")), [])}
        return self.details.get(path, {})

    def download(self, url, dest):
        with open(dest, "wb") as f:
            f.write(b"jpg")


def r(i, title, date, original=None, poster="/p.jpg"):
    return {"id": i, "title": title, "original_title": original or title,
            "release_date": date, "poster_path": poster, "overview": "Sinopsis"}


class TestPick(unittest.TestCase):
    def test_year_decides_between_remakes(self):
        res = [r(2, "Ben-Hur", "2016-08-17"), r(1, "Ben-Hur", "1959-11-18")]
        self.assertEqual(metadatos.pick(res, "Ben-Hur", "1959")["id"], 1)

    def test_original_title_counts(self):
        res = [r(5, "Lo que el viento se llevó", "1939-12-15", original="Gone with the Wind")]
        self.assertEqual(metadatos.pick(res, "Gone with the wind", "1939")["id"], 5)

    def test_accents_do_not_matter(self):
        res = [r(7, "La gran evasión", "1963-07-04", original="The Great Escape")]
        self.assertEqual(metadatos.pick(res, "La Gran Evasion", "1963")["id"], 7)

    def test_unrelated_result_is_rejected(self):
        res = [r(9, "Mamma mia", "2008-07-10")]
        self.assertIsNone(metadatos.pick(res, "Lge", "1963"))


class TestLibrary(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_lookup_caches_and_downloads(self):
        http = FakeHttp({("Casablanca", "1942"): [r(289, "Casablanca", "1942-11-26")]},
                        {"/movie/289": {"runtime": 102, "title": "Casablanca"}})
        lib = metadatos.Library(http=http, folder=self.dir)
        info = lib.lookup("Casablanca", "1942")
        self.assertEqual((info["title"], info["year"], info["runtime"]), ("Casablanca", "1942", 102))
        self.assertTrue(os.path.exists(lib.cover_path(info)))
        n = len(http.calls)
        lib2 = metadatos.Library(http=http, folder=self.dir)   # cache survives restarts
        self.assertEqual(lib2.lookup("Casablanca", "1942")["tmdb_id"], 289)
        self.assertEqual(len(http.calls), n)

    def test_retries_without_year(self):
        http = FakeHttp({("Los siete magnificos", None): [r(966, "Los siete magníficos", "1960-10-12")]})
        info = metadatos.Library(http=http, folder=self.dir).lookup("Los siete magnificos", "1961")
        self.assertEqual(info["title"], "Los siete magníficos")

    def test_miss_is_remembered(self):
        http = FakeHttp({})
        lib = metadatos.Library(http=http, folder=self.dir)
        self.assertIsNone(lib.lookup("Zzzz", None))
        n = len(http.calls)
        self.assertIsNone(lib.lookup("Zzzz", None))
        self.assertEqual(len(http.calls), n)

    def test_no_key_no_network(self):
        lib = metadatos.Library(http=None, folder=self.dir)
        lib.http = None
        self.assertIsNone(lib.lookup("Casablanca", "1942"))

    def test_apply_to_movie(self):
        http = FakeHttp({("Lo que el viento se llevo", "1939"):
                         [r(770, "Lo que el viento se llevó", "1939-12-15")]},
                        {"/movie/770": {"runtime": 238}})
        lib = metadatos.Library(http=http, folder=self.dir)
        m = medios.Movie("/x/lo.que.el.viento.se.llevo.1939.cd1.avi")
        metadatos.apply(m, lib.lookup(m.title, m.year), lib)
        self.assertEqual(m.title, "Lo que el viento se llevó")
        self.assertEqual(m.duration_text, "3 h 58 min")
        self.assertTrue(m.poster.endswith("770.jpg"))



class FallbackTest(unittest.TestCase):
    def test_drops_words_from_the_end(self):
        from app.metadatos import fallback_titles
        self.assertEqual(fallback_titles("El Jardín de las Palabras ClubAnimeHD")[:2],
                         ["El Jardín de las Palabras ClubAnimeHD", "El Jardín de las Palabras"])
        self.assertEqual(fallback_titles("Casablanca"), ["Casablanca"])
        self.assertEqual(len(fallback_titles("a b c d e f g")), 4)

if __name__ == "__main__":
    unittest.main()
