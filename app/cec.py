"""HDMI-CEC with the Linux kernel framework (/dev/cec*), no libcec.

- Registers the Pi as a "playback device" called "DVD papa" (cec-ctl).
- Remote keys need nothing from us: the kernel turns them into key presses on an
  input device ("vc4-hdmi-0"), read by teclas.EvdevReader like a keyboard.
- A follower thread answers what the TV asks (name, power, menu, active source),
  which LG (SimpLink) and Samsung (Anynet+) check before sending remote keys,
  and turns Play/Pause/Stop/Standby messages into app actions.
"""

import fcntl
import glob
import os
import queue
import select
import struct
import subprocess
import threading
import time

OSD_NAME = "DVD papa"    # shown in the TV's input list; CEC allows ASCII only, 14 chars

# --- kernel interface (include/uapi/linux/cec.h) -------------------------------------
_MSG_FMT = "=QQIIII16sBBBBBBB"
MSG_SIZE = 56  # struct cec_msg, padded to 8 bytes


def _ioc(direction, nr, size):
    return (direction << 30) | (size << 16) | (ord("a") << 8) | nr


_IOW, _IOR, _IOWR = 1, 2, 3
CEC_ADAP_G_PHYS_ADDR = _ioc(_IOR, 1, 2)
LOG_ADDRS_SIZE = 92  # struct cec_log_addrs
CEC_ADAP_G_LOG_ADDRS = _ioc(_IOR, 3, LOG_ADDRS_SIZE)
CEC_TRANSMIT = _ioc(_IOWR, 5, MSG_SIZE)
CEC_RECEIVE = _ioc(_IOWR, 6, MSG_SIZE)
CEC_S_MODE = _ioc(_IOW, 9, 4)
CEC_MODE_INITIATOR = 0x01
CEC_MODE_FOLLOWER = 0x10

BROADCAST = 0xF
TV = 0x0

# opcodes
FEATURE_ABORT = 0x00
IMAGE_VIEW_ON = 0x04
STANDBY = 0x36
PLAY = 0x41
DECK_CONTROL = 0x42
GIVE_OSD_NAME = 0x46
SET_OSD_NAME = 0x47
ROUTING_CHANGE = 0x80
ROUTING_INFO = 0x81
ACTIVE_SOURCE = 0x82
REQUEST_ACTIVE_SOURCE = 0x85
SET_STREAM_PATH = 0x86
MENU_REQUEST = 0x8D
MENU_STATUS = 0x8E
GIVE_DEVICE_POWER_STATUS = 0x8F
REPORT_POWER_STATUS = 0x90
GIVE_DECK_STATUS = 0x1A
DECK_STATUS = 0x1B
INACTIVE_SOURCE = 0x9D
VENDOR_COMMAND_WITH_ID = 0xA0
USER_CONTROL_PRESSED = 0x44
USER_CONTROL_RELEASED = 0x45

# Handled by the kernel itself, or harmless to ignore without answering
_IGNORED = {FEATURE_ABORT, USER_CONTROL_PRESSED, USER_CONTROL_RELEASED, ACTIVE_SOURCE,
            INACTIVE_SOURCE, ROUTING_CHANGE, ROUTING_INFO, 0x83, 0x84, 0x87, 0x8C, 0x9E,
            0x9F, 0xA5, 0xA6, VENDOR_COMMAND_WITH_ID, 0x89, 0x8A}

# deck status values
DECK_PLAY, DECK_STILL, DECK_STOP = 0x11, 0x12, 0x1A


def pack_msg(initiator, dest, opcode, *data, timeout=1000):
    raw = bytes([(initiator << 4) | dest, opcode, *data])
    return struct.pack(_MSG_FMT, 0, 0, len(raw), timeout, 0, 0, raw.ljust(16, b"\0"),
                       0, 0, 0, 0, 0, 0, 0).ljust(MSG_SIZE, b"\0")


def unpack_msg(buf):
    f = struct.unpack(_MSG_FMT, buf[:struct.calcsize(_MSG_FMT)])
    length, raw = f[2], f[6]
    return raw[:length]


def pa_text(pa):
    return ".".join(f"{(pa >> s) & 0xF:x}" for s in (12, 8, 4, 0))


# --- protocol logic (pure, so it can be tested without a TV) ------------------------

class Brain:
    """Decides the answer to each message. Returns (replies, actions)."""

    def __init__(self):
        self.pa = 0xFFFF       # our physical address
        self.la = None         # our logical address (4 = playback device 1)
        self.active = False    # are we the TV's current source?
        self.deck = DECK_STOP

    def handle(self, raw):
        replies, actions = [], []
        if len(raw) < 2 or self.la is None:
            return replies, actions
        src, dest, op, data = raw[0] >> 4, raw[0] & 0xF, raw[1], raw[2:]
        directed = dest == self.la
        if dest not in (self.la, BROADCAST) or src == self.la:
            return replies, actions

        def to_src(opcode, *d):
            replies.append((src, opcode, *d))

        def active_source():
            self.active = True
            replies.append((BROADCAST, ACTIVE_SOURCE, self.pa >> 8, self.pa & 0xFF))

        if op == GIVE_OSD_NAME:
            to_src(SET_OSD_NAME, *OSD_NAME.encode("ascii"))
        elif op == GIVE_DEVICE_POWER_STATUS:
            to_src(REPORT_POWER_STATUS, 0x00)          # on
        elif op == MENU_REQUEST:
            to_src(MENU_STATUS, 0x00)                  # menu active: TV sends keys
        elif op == GIVE_DECK_STATUS:
            to_src(DECK_STATUS, self.deck)
        elif op == REQUEST_ACTIVE_SOURCE:
            if self.active:
                active_source()
        elif op == SET_STREAM_PATH and len(data) >= 2:
            if (data[0] << 8 | data[1]) == self.pa:
                active_source()
        elif op == ACTIVE_SOURCE and len(data) >= 2:
            self.active = (data[0] << 8 | data[1]) == self.pa
        elif op == STANDBY:
            self.active = False
            actions.append("standby")
        elif op == PLAY and data:
            # 0x24 play forward, 0x25 still (pause)
            actions.append("pause" if data[0] == 0x25 else "play")
        elif op == DECK_CONTROL and data:
            # 3 = stop, 4 = eject
            if data[0] in (3, 4):
                actions.append("stop")
        elif op in _IGNORED:
            pass
        elif directed:
            to_src(FEATURE_ABORT, op, 0x00)            # unrecognised opcode
        return replies, actions


# --- device handling ------------------------------------------------------------------

class Cec:
    def __init__(self):
        self.devices = sorted(glob.glob("/dev/cec[0-9]*"))
        self.actions = queue.Queue()
        self.brains = {}
        self.fds = {}
        self._want_source = False
        self._lock = threading.Lock()
        self.ok = False

    @property
    def available(self):
        return bool(self.devices)

    def start(self):
        """Configure every HDMI port and start answering the TV. Never raises."""
        for dev in self.devices:
            try:
                subprocess.run(["cec-ctl", "-d", dev, "-s", "--playback", "-o", OSD_NAME],
                               capture_output=True, timeout=10)
                fd = os.open(dev, os.O_RDWR | os.O_NONBLOCK)
                fcntl.ioctl(fd, CEC_S_MODE, struct.pack("I", CEC_MODE_INITIATOR | CEC_MODE_FOLLOWER))
                self.fds[dev] = fd
                self.brains[dev] = Brain()
            except (OSError, subprocess.SubprocessError):
                continue
        self.ok = bool(self.fds)
        if self.ok:
            threading.Thread(target=self._run, daemon=True).start()
        return self.ok

    def _refresh_addresses(self):
        for dev, fd in self.fds.items():
            b = self.brains[dev]
            try:
                b.pa = struct.unpack("H", fcntl.ioctl(fd, CEC_ADAP_G_PHYS_ADDR, b"\0\0"))[0]
                la = fcntl.ioctl(fd, CEC_ADAP_G_LOG_ADDRS, bytes(LOG_ADDRS_SIZE))
                mask = struct.unpack_from("H", la, 4)[0]
                b.la = la[0] if mask and la[0] != 0xF else None
            except OSError:
                b.pa, b.la = 0xFFFF, None

    def _send(self, dev, dest, opcode, *data):
        b = self.brains[dev]
        if b.la is None:
            return False
        try:
            fcntl.ioctl(self.fds[dev], CEC_TRANSMIT,
                        bytearray(pack_msg(b.la, dest, opcode, *data)))
            return True
        except OSError:
            return False

    def connected(self):
        return [d for d, b in self.brains.items() if b.pa != 0xFFFF]

    def show_me(self):
        """Turn the TV on and switch it to the Pi (when a disc/stick goes in, at start)."""
        self._want_source = True

    def set_deck(self, status):
        for b in self.brains.values():
            b.deck = status

    def _do_show_me(self):
        sent = False
        for dev in self.connected():
            b = self.brains[dev]
            # Image View On must be the first message (kernel CEC docs)
            if self._send(dev, TV, IMAGE_VIEW_ON):
                time.sleep(0.3)
                self._send(dev, BROADCAST, ACTIVE_SOURCE, b.pa >> 8, b.pa & 0xFF)
                b.active = True
                sent = True
        return sent

    def _run(self):
        last_refresh = 0.0
        while True:
            now = time.monotonic()
            if now - last_refresh > 2:
                self._refresh_addresses()
                last_refresh = now
            if self._want_source and self._do_show_me():
                self._want_source = False
            fds = list(self.fds.values())
            r, _, _ = select.select([], [], [], 0) if not fds else select.select(fds, [], [], 0.5)
            for dev, fd in self.fds.items():
                if fd not in r:
                    continue
                buf = bytearray(pack_msg(0, 0, 0))
                try:
                    fcntl.ioctl(fd, CEC_RECEIVE, buf)
                except OSError:
                    continue
                replies, actions = self.brains[dev].handle(unpack_msg(bytes(buf)))
                for dest, opcode, *data in replies:
                    self._send(dev, dest, opcode, *data)
                for a in actions:
                    self.actions.put(a)

    def pending_actions(self):
        out = []
        while not self.actions.empty():
            out.append(self.actions.get_nowait())
        return out
