"""Which audio and subtitle tracks papá gets. Run: python -m unittest discover tests"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.reproductor import choose_tracks  # noqa: E402


def a(i, lang=None, title=None):
    return {"type": "audio", "id": i, "lang": lang, "title": title}


def s(i, lang=None, title=None, forced=False, external=False):
    return {"type": "sub", "id": i, "lang": lang, "title": title, "forced": forced,
            "external": external}


class TestTracks(unittest.TestCase):
    def test_english_film_gets_full_spanish_subs_not_signs(self):
        t = [a(1, "eng"), s(1, "spa", "Forzados"), s(2, "spa", "Completos"), s(3, "eng")]
        self.assertEqual(choose_tracks(t), (None, 2, True))

    def test_spanish_audio_only_forced_subs(self):
        t = [a(1, "eng"), a(2, "spa"), s(1, "spa", forced=True), s(2, "spa")]
        self.assertEqual(choose_tracks(t), (2, 1, True))

    def test_spanish_audio_without_forced_means_no_subs(self):
        t = [a(1, "spa"), s(1, "spa")]
        self.assertEqual(choose_tracks(t), (1, "no", True))

    def test_spain_before_latin_america(self):
        t = [a(1, "eng"), s(1, "spa", "Español (Latino)"), s(2, "spa", "Castellano")]
        self.assertEqual(choose_tracks(t)[1], 2)

    def test_external_srt_without_language(self):
        t = [a(1), s(5, external=True)]
        self.assertEqual(choose_tracks(t), (None, 5, True))

    def test_nothing_in_spanish(self):
        t = [a(1, "eng"), s(1, "eng")]
        self.assertEqual(choose_tracks(t), (None, "no", False))

    def test_old_avi_no_tracks(self):
        self.assertEqual(choose_tracks([a(1)]), (None, "no", False))


if __name__ == "__main__":
    unittest.main()


class AudioChoiceTest(unittest.TestCase):
    """Films with more than one audio track: papá can switch, subtitles follow."""
    JARDIN = [{"type": "audio", "id": 1, "title": "Castellano"},
              {"type": "audio", "id": 2, "title": "Japones"},
              {"type": "sub", "id": 1, "title": "Español"},
              {"type": "sub", "id": 2, "title": "ClubAnimeHD"}]

    def player(self):
        from app.reproductor import Player
        p = Player.__new__(Player)
        p._chosen_sub, p.sent = None, []
        p._send = lambda *cmd, callback=None: p.sent.append(cmd) or (callback and callback(self.JARDIN))
        return p

    def test_names_and_switch(self):
        p = self.player()
        p._on_tracks(self.JARDIN)
        self.assertEqual(p.audio_tracks, [(1, "Castellano"), (2, "Japonés")])
        self.assertIn(("set_property", "sid", "no"), p.sent)
        self.assertEqual(p.next_audio(), "Japonés")
        self.assertEqual(p.sent[-1], ("set_property", "sid", 1))   # Spanish subtitles on
        self.assertEqual(p.next_audio(), "Castellano")
        self.assertEqual(p.sent[-1], ("set_property", "sid", "no"))

    def test_single_track_has_no_choice(self):
        p = self.player()
        p._on_tracks([{"type": "audio", "id": 1, "lang": "spa"}])
        self.assertEqual(p.audio_tracks, [])
        self.assertEqual(p.next_audio(), "")

    def test_names_without_title(self):
        from app.reproductor import audio_name
        self.assertEqual(audio_name({"lang": "eng"}, 2), "Inglés")
        self.assertEqual(audio_name({}, 3), "Pista 3")
        for junk in ("Track 1", "AC3 5.1", "Stereo", "Audio 2", "DTS-HD 6ch", "Pista 2"):
            self.assertEqual(audio_name({"title": junk}, 2), "Pista 2", junk)
        self.assertEqual(audio_name({"title": "AC3 5.1", "lang": "eng"}, 2), "Inglés")
        self.assertEqual(audio_name({"title": "Comentarios del director"}, 3), "Comentarios del director")
