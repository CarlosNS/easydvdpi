"""Internet connection: status, nearby wifi networks, connecting, and the Pi's own
temporary network for setting it up from a phone.

On the Pi everything goes through NetworkManager (nmcli). It already prefers the
cable over wifi and joins any saved network by itself, so most of the time there is
nothing to do. On the PC a fake backend lets the screens be tried with the keyboard
(F4 toggles internet)."""

import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time

HOTSPOT_NAME = "dvdpapa-configurar"
HOTSPOT_SSID = "Peliculas-Configurar"
HOTSPOT_IP = "10.42.0.1"      # NetworkManager's default address for a shared network
# Port 80 and a DNS that answers every name with the Pi (system/dvdpapa-portal.conf): phones
# then see a "sign in to the network" page and open it over this wifi. On a plain port,
# Android keeps using mobile data for the page (this wifi has no internet) and it never loads.
WEB_PORTS = (80, 8080)
STARTING_S = 40          # after starting, how long to look before saying there is no internet
STATUS_EVERY_S = 10


def split_terse(line):
    """Split one line of `nmcli -t` output: ':' separates fields, '\\:' is a literal colon."""
    out, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def parse_scan(text, saved=()):
    """`nmcli -t -f SSID,SIGNAL,SECURITY device wifi list` -> best first, one per name."""
    best = {}
    for line in text.splitlines():
        parts = split_terse(line)
        if len(parts) < 3 or not parts[0] or parts[0] == HOTSPOT_SSID:
            continue
        ssid, security = parts[0], parts[2].strip()
        try:
            signal = int(parts[1])
        except ValueError:
            signal = 0
        if ssid not in best or signal > best[ssid]["signal"]:
            best[ssid] = {"ssid": ssid, "signal": signal,
                          "secure": security not in ("", "--"), "saved": ssid in saved}
    return sorted(best.values(), key=lambda n: (not n["saved"], -n["signal"]))


def bars(signal):
    """0-100 -> 1-4 bars, like a phone."""
    return 4 if signal >= 70 else 3 if signal >= 50 else 2 if signal >= 30 else 1


def parse_wifi_txt(text):
    """The USB stick file: 'red: X' / 'contraseña: Y' pairs, blank line between networks.
    Also accepts ssid/nombre and clave/password/contrasena, any case."""
    nets, cur = [], {}
    for raw in text.splitlines() + [""]:
        line = raw.strip().lstrip("\ufeff")
        if not line:
            if cur.get("ssid"):
                nets.append({"ssid": cur["ssid"], "password": cur.get("password", "")})
            cur = {}
            continue
        m = re.match(r"([^:=]+)[:=]\s?(.*)$", line)
        if not m:
            continue
        key = m.group(1).strip().lower()
        val = m.group(2).rstrip()
        if key in ("red", "wifi", "ssid", "nombre", "name"):
            if cur.get("ssid"):          # a new network without a blank line before it
                nets.append({"ssid": cur["ssid"], "password": cur.get("password", "")})
                cur = {}
            cur["ssid"] = val.strip()
        elif key in ("contraseña", "contrasena", "clave", "password", "pass", "psk"):
            cur["password"] = val
    return nets


def wifi_qr_text(ssid, password):
    """What phones expect in a QR code to join a wifi network."""
    def esc(s):
        return re.sub(r'([\\;,:"])', r"\\\1", s)
    return f"WIFI:T:WPA;S:{esc(ssid)};P:{esc(password)};;"


class NmNet:
    """Real backend: NetworkManager through nmcli."""

    def __init__(self):
        self.ifname = "wlan0"

    def _run(self, *args, timeout=40):
        r = subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def status(self):
        """{'online': bool, 'via': 'cable'|'wifi'|None, 'ssid': str|None, 'joining': bool}"""
        code, out = self._run("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", timeout=10)
        via, ssid, joining = None, None, False
        for line in out.splitlines():
            dev, kind, state, con = (split_terse(line) + ["", "", "", ""])[:4]
            if state.startswith("connecting") and kind in ("ethernet", "wifi") \
                    and con != HOTSPOT_NAME:
                joining = True
            if state != "connected" or con == HOTSPOT_NAME:
                continue
            if kind == "ethernet":
                via = "cable"
            elif kind == "wifi" and via is None:
                via, ssid = "wifi", con
                self.ifname = dev
            if kind == "wifi" and dev:
                self.ifname = dev
        code, conn = self._run("-t", "-f", "CONNECTIVITY", "general", timeout=10)
        conn = conn.strip()
        online = via is not None and conn in ("full", "unknown")
        if ssid:   # profile name (e.g. 'netplan-wlan0-Casa') -> the network's real name
            ssid = {v: k for k, v in self.saved_map().items()}.get(ssid, ssid)
        return {"online": online, "via": via if online else None, "ssid": ssid,
                "joining": joining and not online}

    def saved_map(self):
        """{network name: NetworkManager profile name} of the saved wifi networks."""
        code, out = self._run("-t", "-f", "NAME,TYPE", "connection", "show", timeout=10)
        found = {}
        for line in out.splitlines():
            name, kind = (split_terse(line) + [""])[:2]
            if kind != "802-11-wireless" or name == HOTSPOT_NAME:
                continue
            c, ssid = self._run("-g", "802-11-wireless.ssid", "connection", "show", "id", name,
                                timeout=10)
            ssid = ssid.strip() if c == 0 else ""
            found[ssid or name] = name
        return found

    def saved(self):
        return list(self.saved_map())

    def scan(self):
        saved = self.saved()
        code, out = self._run("-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                              "--rescan", "yes", timeout=30)
        return parse_scan(out, saved)

    def connect(self, ssid, password=None):
        """Join a network (saved, open or with a password). Returns (ok, short reason)."""
        saved = self.saved_map()
        if password is None and ssid in saved:
            code, out = self._run("--wait", "30", "connection", "up", "id", saved[ssid])
            return code == 0, out.strip()[-200:]
        existed = ssid in saved
        # The password goes on nmcli's command line for a few seconds: fine on a
        # single-user appliance, and NetworkManager stores it root-only afterwards.
        if password:
            # Saved first, then joined: "device wifi connect" needs the network in a
            # recent scan, and right after the phone network there is none (it then
            # fails with "key-mgmt: property is missing" on a network already saved).
            if not self.add_saved(ssid, password):
                return False, "could not save the network"
            code, out = self._run("--wait", "30", "connection", "up", "id",
                                  self.saved_map().get(ssid, ssid))
        else:
            self._run("device", "wifi", "rescan", "ifname", self.ifname, timeout=10)
            time.sleep(3)
            code, out = self._run("--wait", "30", "device", "wifi", "connect", ssid,
                                  "ifname", self.ifname)
        if code != 0 and not existed:
            self._run("connection", "delete", "id", ssid, timeout=10)
        return code == 0, out.strip()[-200:]

    def add_saved(self, ssid, password):
        """Save a network (from wifi.txt) without necessarily joining it now."""
        saved = self.saved_map()
        if ssid in saved:
            args = ["connection", "modify", "id", saved[ssid]]
        else:
            args = ["connection", "add", "type", "wifi", "con-name", ssid, "ifname", "*",
                    "ssid", ssid]
        if password:
            args += ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", password]
        code, out = self._run(*args, timeout=15)
        return code == 0

    def hotspot_start(self):
        """Create the temporary network for the phone. Returns its password."""
        password = "".join(secrets.choice("23456789") for _ in range(8))
        self._run("connection", "delete", "id", HOTSPOT_NAME, timeout=10)
        code, out = self._run("device", "wifi", "hotspot", "ifname", self.ifname,
                              "con-name", HOTSPOT_NAME, "ssid", HOTSPOT_SSID,
                              "band", "bg", "password", password)
        if code != 0:
            raise RuntimeError(out.strip()[-200:])
        self._run("connection", "modify", HOTSPOT_NAME, "connection.autoconnect", "no", timeout=10)
        return password

    def hotspot_stop(self):
        self._run("connection", "down", "id", HOTSPOT_NAME, timeout=20)
        self._run("connection", "delete", "id", HOTSPOT_NAME, timeout=10)


class FakeNet:
    """PC backend for trying the screens: nothing touches the real network."""

    def __init__(self):
        self.online = False
        self.via = None
        self.ssid = None
        self.saved_nets = ["Casa de papá"]
        self.nets = [
            {"ssid": "MiFibra-21C4", "signal": 82, "secure": True},
            {"ssid": "vodafone7B10", "signal": 61, "secure": True},
            {"ssid": "Invitados", "signal": 40, "secure": False},
            {"ssid": "Casa de papá", "signal": 35, "secure": True},
            {"ssid": "DIRECT-HP-Impresora", "signal": 18, "secure": True},
            {"ssid": "Vecino 3B", "signal": 12, "secure": True},
        ]

    def toggle(self):
        self.online = not self.online
        self.via = "cable" if self.online else None
        self.ssid = None

    def status(self):
        return {"online": self.online, "via": self.via, "ssid": self.ssid}

    def saved(self):
        return list(self.saved_nets)

    def scan(self):
        time.sleep(1.0)
        return [dict(n, saved=n["ssid"] in self.saved_nets)
                for n in sorted(self.nets, key=lambda n: (n["ssid"] not in self.saved_nets, -n["signal"]))]

    def connect(self, ssid, password=None):
        time.sleep(2.0)
        known = ssid in self.saved_nets and password is None
        open_net = any(n["ssid"] == ssid and not n["secure"] for n in self.nets)
        if known or open_net or (password and len(password) >= 8):
            self.online, self.via, self.ssid = True, "wifi", ssid
            if ssid not in self.saved_nets:
                self.saved_nets.append(ssid)
            return True, ""
        return False, "Secrets were required, but not provided"

    def add_saved(self, ssid, password):
        if ssid not in self.saved_nets:
            self.saved_nets.append(ssid)
        return True

    def hotspot_start(self):
        time.sleep(0.5)
        return "12345678"

    def hotspot_stop(self):
        pass


def make_net(force_fake=False):
    if not force_fake and sys.platform.startswith("linux") and shutil.which("nmcli"):
        return NmNet()
    return FakeNet()


class Monitor:
    """Checks the connection every few seconds in the background."""

    def __init__(self, net, on_change):
        self.net = net
        self.on_change = on_change
        self.started = time.monotonic()
        self.found = False        # there has been internet since the app started
        self.status = self._with_phase({"online": False, "via": None, "ssid": None})
        self.paused = False        # while the phone network is up, the answer is meaningless
        self._wake = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def refresh(self):
        self._wake.set()

    def _with_phase(self, st):
        """Adds 'phase': 'joining' a network, 'searching' for one (only just after
        starting) or None. Saying 'no internet' while it is still starting is a lie."""
        self.found = self.found or st["online"]
        phase = None
        if not st["online"]:
            if st.get("joining"):
                phase = "joining"
            elif not self.found and time.monotonic() - self.started < STARTING_S:
                phase = "searching"
        return {"online": st["online"], "via": st["via"], "ssid": st["ssid"], "phase": phase}

    def _loop(self):
        while True:
            if not self.paused:
                try:
                    st = self.net.status()
                except Exception:
                    st = {"online": False, "via": None, "ssid": None}
                st = self._with_phase(st)
                if st != self.status:
                    self.status = st
                    self.on_change()
            self._wake.wait(1.5 if self.status["phase"] else STATUS_EVERY_S)
            self._wake.clear()


def find_wifi_txt(root):
    """wifi.txt at the top of a USB stick (any capitalisation)."""
    try:
        for name in os.listdir(root):
            if name.lower() == "wifi.txt":
                return os.path.join(root, name)
    except OSError:
        pass
    return None
