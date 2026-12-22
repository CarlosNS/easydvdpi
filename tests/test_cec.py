"""CEC answers, checked without a TV. Run: python -m unittest discover tests"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if sys.platform != "win32":
    from app import cec
else:  # fcntl does not exist on Windows; the protocol logic does not need it
    import types
    sys.modules["fcntl"] = types.ModuleType("fcntl")
    from app import cec

PA = 0x1000  # HDMI 1


def brain():
    b = cec.Brain()
    b.pa, b.la = PA, 4
    return b


def msg(src, dest, op, *data):
    return bytes([(src << 4) | dest, op, *data])


class TestBrain(unittest.TestCase):
    def test_osd_name(self):
        replies, _ = brain().handle(msg(0, 4, cec.GIVE_OSD_NAME))
        self.assertEqual(replies, [(0, cec.SET_OSD_NAME, *b"DVD papa")])

    def test_power_status_on(self):
        replies, _ = brain().handle(msg(0, 4, cec.GIVE_DEVICE_POWER_STATUS))
        self.assertEqual(replies, [(0, cec.REPORT_POWER_STATUS, 0)])

    def test_menu_active_so_the_tv_sends_keys(self):
        replies, _ = brain().handle(msg(0, 4, cec.MENU_REQUEST, 2))
        self.assertEqual(replies, [(0, cec.MENU_STATUS, 0)])

    def test_set_stream_path_to_us(self):
        b = brain()
        replies, _ = b.handle(msg(0, 0xF, cec.SET_STREAM_PATH, 0x10, 0x00))
        self.assertEqual(replies, [(0xF, cec.ACTIVE_SOURCE, 0x10, 0x00)])
        self.assertTrue(b.active)

    def test_set_stream_path_elsewhere(self):
        replies, _ = brain().handle(msg(0, 0xF, cec.SET_STREAM_PATH, 0x20, 0x00))
        self.assertEqual(replies, [])

    def test_request_active_source_only_when_active(self):
        b = brain()
        self.assertEqual(b.handle(msg(0, 0xF, cec.REQUEST_ACTIVE_SOURCE))[0], [])
        b.active = True
        self.assertEqual(b.handle(msg(0, 0xF, cec.REQUEST_ACTIVE_SOURCE))[0],
                         [(0xF, cec.ACTIVE_SOURCE, 0x10, 0x00)])

    def test_other_device_becomes_active(self):
        b = brain()
        b.active = True
        b.handle(msg(8, 0xF, cec.ACTIVE_SOURCE, 0x20, 0x00))
        self.assertFalse(b.active)

    def test_standby_pauses(self):
        _, actions = brain().handle(msg(0, 0xF, cec.STANDBY))
        self.assertEqual(actions, ["standby"])

    def test_play_pause_stop(self):
        b = brain()
        self.assertEqual(b.handle(msg(0, 4, cec.PLAY, 0x24))[1], ["play"])
        self.assertEqual(b.handle(msg(0, 4, cec.PLAY, 0x25))[1], ["pause"])
        self.assertEqual(b.handle(msg(0, 4, cec.DECK_CONTROL, 3))[1], ["stop"])

    def test_unknown_directed_gets_feature_abort(self):
        replies, _ = brain().handle(msg(0, 4, 0x91))
        self.assertEqual(replies, [(0, cec.FEATURE_ABORT, 0x91, 0)])

    def test_unknown_broadcast_is_ignored(self):
        self.assertEqual(brain().handle(msg(0, 0xF, 0x32, 1, 2, 3))[0], [])

    def test_messages_for_others_are_ignored(self):
        self.assertEqual(brain().handle(msg(0, 8, cec.GIVE_OSD_NAME)), ([], []))

    def test_not_configured_yet(self):
        b = cec.Brain()
        self.assertEqual(b.handle(msg(0, 4, cec.GIVE_OSD_NAME)), ([], []))

    def test_message_packing(self):
        buf = cec.pack_msg(4, 0, cec.IMAGE_VIEW_ON)
        self.assertEqual(len(buf), cec.MSG_SIZE)
        self.assertEqual(cec.unpack_msg(buf), bytes([0x40, cec.IMAGE_VIEW_ON]))


if __name__ == "__main__":
    unittest.main()
