"""Network helpers (no real network). Run: python -m unittest discover tests"""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import red  # noqa: E402
from app.web_wifi import page  # noqa: E402


class TestNmcliParsing(unittest.TestCase):
    def test_escaped_colons(self):
        self.assertEqual(red.split_terse(r"Mi\:Red:80:WPA2"), ["Mi:Red", "80", "WPA2"])

    def test_scan_dedupes_sorts_and_hides_own_network(self):
        out = "\n".join(["Vecino:30:WPA2", "Casa:55:WPA2", "Casa:71:WPA2", ":90:WPA2",
                         "Abierta:40:", f"{red.HOTSPOT_SSID}:99:WPA2", "Guardada:20:WPA2"])
        nets = red.parse_scan(out, saved=["Guardada"])
        self.assertEqual([n["ssid"] for n in nets], ["Guardada", "Casa", "Abierta", "Vecino"])
        self.assertEqual(nets[1]["signal"], 71)
        self.assertFalse(nets[2]["secure"])
        self.assertTrue(nets[0]["saved"])

    def test_bars(self):
        self.assertEqual([red.bars(s) for s in (90, 55, 35, 5)], [4, 3, 2, 1])


class TestWifiTxt(unittest.TestCase):
    def test_two_networks(self):
        txt = "\ufeffred: MiFibra-21C4\ncontraseña: abc: 123 \n\nRed: Móvil de Carlos\nClave=otra\n"
        self.assertEqual(red.parse_wifi_txt(txt), [
            {"ssid": "MiFibra-21C4", "password": "abc: 123"},
            {"ssid": "Móvil de Carlos", "password": "otra"}])

    def test_no_blank_line_and_open_network(self):
        txt = "ssid: Uno\npassword: 12345678\nssid: Invitados\n"
        self.assertEqual(red.parse_wifi_txt(txt), [
            {"ssid": "Uno", "password": "12345678"}, {"ssid": "Invitados", "password": ""}])

    def test_junk_ignored(self):
        self.assertEqual(red.parse_wifi_txt("hola\n\n# nada\n"), [])


class TestQrAndPage(unittest.TestCase):
    def test_wifi_qr_escapes(self):
        self.assertEqual(red.wifi_qr_text("Mi;Red", 'a"b'), 'WIFI:T:WPA;S:Mi\\;Red;P:a\\"b;;')

    def test_page_escapes_names(self):
        html = page([{"ssid": "<script>", "signal": 80, "secure": True, "saved": False}])
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)


class TestFake(unittest.TestCase):
    def test_short_password_fails(self):
        n = red.FakeNet()
        n.connect = n.connect.__func__.__get__(n)
        import time
        orig, time.sleep = time.sleep, lambda s: None
        try:
            self.assertFalse(n.connect("MiFibra-21C4", "corta")[0])
            self.assertTrue(n.connect("MiFibra-21C4", "larga123")[0])
            self.assertEqual(n.status()["ssid"], "MiFibra-21C4")
        finally:
            time.sleep = orig


class PhaseTest(unittest.TestCase):
    OFF = {"online": False, "via": None, "ssid": None}

    def _monitor(self, age):
        m = red.Monitor.__new__(red.Monitor)      # without its thread
        m.started, m.found = time.monotonic() - age, False
        return m

    def test_looks_first_and_then_says_there_is_none(self):
        self.assertEqual(self._monitor(5)._with_phase(self.OFF)["phase"], "searching")
        self.assertIsNone(self._monitor(red.STARTING_S + 1)._with_phase(self.OFF)["phase"])

    def test_joining_and_lost(self):
        m = self._monitor(5)
        self.assertEqual(m._with_phase(dict(self.OFF, joining=True))["phase"], "joining")
        self.assertIsNone(m._with_phase({"online": True, "via": "wifi", "ssid": "x"})["phase"])
        self.assertIsNone(m._with_phase(self.OFF)["phase"])     # it was there and it went


if __name__ == "__main__":
    unittest.main()


class KeyboardTest(unittest.TestCase):
    """On-screen keyboard: wraps at the edges, double MAYÚS locks capitals."""

    def kb(self):
        import types
        from app.pantallas.internet import Teclado
        return Teclado(types.SimpleNamespace(dirty=False), None, "Casa")

    def test_wraps(self):
        from app import teclas as T
        k = self.kb()
        k.col = 0
        k.on_action(T.LEFT)
        self.assertEqual(k.col, 9)
        k.on_action(T.RIGHT)
        self.assertEqual(k.col, 0)

    def test_caps_lock(self):
        from app.pantallas.internet import SPECIAL
        k = self.kb()
        shift = SPECIAL.index("shift")
        k.press(4, shift)
        k.press(1, 0)
        k.press(1, 1)
        self.assertEqual(k.password, "Qw")             # one press: one capital
        k.press(4, shift)
        k.press(4, shift)
        k.press(1, 0)
        k.press(1, 1)
        self.assertEqual(k.password, "QwQW")           # twice in a row: stays
        k.press(4, shift)
        k.press(1, 0)
        self.assertEqual(k.password, "QwQWq")          # once more: off

    def test_slow_second_press_is_not_lock(self):
        from app.pantallas.internet import SPECIAL
        k = self.kb()
        shift = SPECIAL.index("shift")
        k.press(4, shift)
        k._shift_at -= 5
        k.press(4, shift)
        self.assertFalse(k.caps or k.shift)


class ConnectTest(unittest.TestCase):
    """Real NetworkManager commands for joining a network."""

    def net(self, saved):
        n = red.NmNet.__new__(red.NmNet)
        n.ifname, n.calls = "wlan0", []
        n.saved_map = lambda: dict(saved)
        n._run = lambda *a, timeout=None: n.calls.append(a) or (0, "")
        return n

    def test_password_saves_then_joins_without_scan(self):
        # after the phone network there is no scan: "device wifi connect" failed here
        n = self.net({"Merlos": "Merlos"})
        self.assertTrue(n.connect("Merlos", "clave1234")[0])
        self.assertEqual(n.calls[0][:4], ("connection", "modify", "id", "Merlos"))
        self.assertIn("wpa-psk", n.calls[0])
        self.assertEqual(n.calls[1], ("--wait", "30", "connection", "up", "id", "Merlos"))
        self.assertFalse(any("device" in c for c in n.calls))
