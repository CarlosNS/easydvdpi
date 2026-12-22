"""Is the Raspberry getting enough power? (weak charger, DVD drive drawing too much)

The firmware raises an 'under-voltage' flag (bit 0 of get_throttled) whenever the
supply drops below ~4.63 V. One dip can happen when a disc spins up, so the warning
only shows once it has been seen WARN_AFTER times, and it goes away by itself
CLEAR_AFTER_S seconds after the last one."""

import glob
import shutil
import subprocess
import threading
import time

UNDER_VOLTAGE_NOW = 0x1
CHECK_EVERY_S = 5
WARN_AFTER = 2
CLEAR_AFTER_S = 600


def parse_throttled(text):
    """'throttled=0x50005' (vcgencmd) or '50005' (sysfs) -> int, or None."""
    text = (text or "").strip().split("=")[-1]
    try:
        return int(text, 16)
    except ValueError:
        return None


def read_flags():
    # kernel's own alarm first (no extra program), then the firmware tool
    for name in glob.glob("/sys/class/hwmon/hwmon*/name"):
        try:
            with open(name) as f:
                if f.read().strip() != "rpi_volt":
                    continue
            with open(name[:-4] + "in0_lcrit_alarm") as f:
                return UNDER_VOLTAGE_NOW if f.read().strip() == "1" else 0
        except OSError:
            pass
    if shutil.which("vcgencmd"):
        try:
            r = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True,
                               text=True, timeout=3)
            return parse_throttled(r.stdout)
        except (OSError, subprocess.SubprocessError):
            pass
    return None


class Tracker:
    """Pure logic, so it can be tested: feed it readings, ask if it should warn."""

    def __init__(self):
        self.seen = 0
        self.last = None

    def feed(self, flags, now):
        if flags is not None and flags & UNDER_VOLTAGE_NOW:
            self.seen += 1
            self.last = now
        elif self.last is not None and now - self.last > CLEAR_AFTER_S:
            self.seen, self.last = 0, None

    @property
    def warn(self):
        return self.seen >= WARN_AFTER


class Monitor:
    """Background check every few seconds. 'available' is False on a PC."""

    def __init__(self, on_change, reader=read_flags):
        self.reader = reader
        self.on_change = on_change
        self.tracker = Tracker()
        self.available = reader() is not None
        self.fake = False             # PC: F5 pretends the power is low
        if self.available:
            threading.Thread(target=self._loop, daemon=True).start()

    @property
    def low(self):
        return self.fake or self.tracker.warn

    def toggle_fake(self):
        self.fake = not self.fake
        self.on_change()

    def _loop(self):
        while True:
            before = self.tracker.warn
            self.tracker.feed(self.reader(), time.monotonic())
            if self.tracker.warn != before:
                self.on_change()
            time.sleep(CHECK_EVERY_S)
