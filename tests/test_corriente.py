import unittest

from app import corriente as C


class ParseTest(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(C.parse_throttled("throttled=0x50005\n"), 0x50005)
        self.assertEqual(C.parse_throttled("0"), 0)
        self.assertIsNone(C.parse_throttled("error"))


class TrackerTest(unittest.TestCase):
    def test_one_dip_is_not_enough(self):
        t = C.Tracker()
        t.feed(0x1, 0)
        self.assertFalse(t.warn)
        t.feed(0x0, 5)
        t.feed(0x1, 10)
        self.assertTrue(t.warn)

    def test_clears_after_a_while(self):
        t = C.Tracker()
        t.feed(0x1, 0)
        t.feed(0x1, 5)
        t.feed(0x0, 5 + C.CLEAR_AFTER_S - 1)
        self.assertTrue(t.warn)
        t.feed(0x0, 5 + C.CLEAR_AFTER_S + 1)
        self.assertFalse(t.warn)

    def test_past_flags_alone_do_not_warn(self):
        t = C.Tracker()
        for i in range(5):
            t.feed(0x50000, i)           # "happened since boot" bits only
        self.assertFalse(t.warn)


class MonitorTest(unittest.TestCase):
    def test_pc_has_no_sensor(self):
        m = C.Monitor(lambda: None, reader=lambda: None)
        self.assertFalse(m.available)
        self.assertFalse(m.low)
        m.toggle_fake()
        self.assertTrue(m.low)


if __name__ == "__main__":
    unittest.main()
