#!/usr/bin/env python3
"""
Seed the World: a live, local command center for your qBittorrent swarm.

It reads qBittorrent's Web API and follows every peer connection. It only ever
writes to qBittorrent when you ask it to: the kill switch (stops torrents if
your VPN drops, when armed) and banning a peer. It enriches each peer with:
  * city / region / ISP / ASN / VPN-proxy / datacenter flags (ip-api.com, cached)
  * reverse DNS hostname
  * ping round-trip time and TTL (ICMP, with a TCP fallback)
  * distance, bearing and the speed-of-light limit from your location
The exe looks for new releases on GitHub and can update itself.
It prints a live connection log in its console window, keeps lifetime achievements
and "stats for nerds", and serves a dashboard on http://127.0.0.1:8765/
(only reachable from this PC).

Standard library only. Python 3.8+.
"""
import argparse
import base64
import bisect
import collections
import concurrent.futures
import gzip
import ctypes
import hashlib
import http.client
import http.cookiejar
import http.server
import ipaddress
import json
import math
import os
import random
import re
import hmac
import secrets
import shutil
import socket
import socketserver
import sqlite3
import ssl
import struct
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone

VERSION = "3.2.0"
HERE = os.path.dirname(os.path.abspath(__file__))
FROZEN = bool(getattr(sys, "frozen", False))  # running as SeedTheWorld.exe (PyInstaller)
WEB = os.path.join(getattr(sys, "_MEIPASS", HERE), "web")

# --------------------------------------------------------------------------- helpers


def now():
    return time.time()


def ticking():
    """For waiting: goes on evenly when the PC's clock is set."""
    return time.monotonic()


def data_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(base, "SwarmScope")  # the app's old name: kept so achievements and settings carry over
    os.makedirs(d, exist_ok=True)
    return d


NUM, BAD = object(), object()


def fit(v, shape):
    """v without the parts that aren't what this app writes there (a damaged or hand-edited file), BAD if nothing is left.
    Shapes: NUM, a type, (shape,) = or None, [shape], a function, {"key": shape, "needed!": shape, "": every other key}.
    Keys a shape doesn't mention are left alone: they can be from an older or newer version."""
    if shape is NUM:
        return v if type(v) in (int, float) and abs(v) < 1e300 else BAD
    if isinstance(shape, tuple):
        v = None if v is None else fit(v, shape[0])
        return None if v is BAD else v
    if isinstance(shape, type):
        return v if isinstance(v, shape) else BAD
    if callable(shape):
        return shape(v)
    if not isinstance(v, type(shape)):
        return BAD
    if isinstance(shape, list):
        return [x for x in (fit(x, shape[0]) for x in v) if x is not BAD]
    out = {}
    for k, x in v.items():
        s = shape.get(k, shape.get(k + "!", shape.get("")))
        x = x if s is None else fit(x, s)
        if x is not BAD:
            out[k] = x
    return BAD if any(k[-1:] == "!" and k[:-1] not in out for k in shape) else out


def _geo(v):
    """A saved location: all of it or nothing, it can always be looked up again."""
    ok = fit(v, {"status!": str, "lat": (NUM,), "lon": (NUM,), "offset": (NUM,), "_t": _time, "country": _text, "countryCode": _text,
                 "region": _text, "regionName": _text, "city": _text, "isp": _text, "org": _text, "as": _text, "asname": _text,
                 "timezone": _text}) == v
    return v if ok and (v.get("lat") is None) == (v.get("lon") is None) else BAD


_text, _conn = (str,), ({"ip!": str, "port": (NUM,), "city": (str,), "region": (str,), "country": (str,), "cc": (str,), "client": (str,),
                         "isp": (str,), "host": (str,), "dist": (NUM,), "lat": (NUM,), "lon": (NUM,)},)
_time = lambda v: v if type(v) in (int, float) and 0 <= v < 4e9 else BAD      # Windows can't show any other date
_got = {"t!": _time, "value": (NUM,), "conn": _conn, "torrent": _text}
SHAPES = {
    "config.json": {
        "killswitch": {"iface": str, "last_adapter": _text}, "updates": dict, "qb": {"url": str, "user": str, "pw_s": str},
        "home": {"lat!": NUM, "lon!": NUM, "name!": str, "city": str}, "qb_exe": str, "qb_profile": str, "qb_configuration": str,
        "plus": {"rules": [{"id!": str, "name!": str, "all!": [{"f!": str}], "dur": NUM, "hits": NUM}],
                 "bl": {"subs": [{"url!": str, "name": str, "t": (NUM,), "n": (NUM,), "err": _text}]}, "crawl": {"asns": [str]},
                 "alerts": {"tg_chat": str, "ev": dict, "ntfy_s": str, "discord_s": str, "tg_token_s": str}}},
    "plus.json": {
        "banlist": {"": {"t!": _time, "until": (_time,), "reason": _text, "note": _text, "cl": _text, "cc": _text, "city": _text,
                         "isp": _text, "asn": _text, "src": _text, "score": (NUM,)}},
        "history": {"_day": str, "_cc": [str], "": {"": NUM}}, "disk_stopped": [str],
        "week": {"key!": str, "c!": {"": NUM}, "done!": [str], "ul0": (NUM,), "seen": {"cc!": [str], "enc!": NUM}, "night0": NUM}},
    "achievements.json": {
        "unlocked": {"": _got}, "regions": {"": dict(_got, **{"n!": NUM})}, "continents": {"": _got}, "vals": {"": NUM},
        "since": _time, "scale": NUM,
        "sets": {"sights": [str], "": [lambda v: v if isinstance(v, (str, int, float)) else BAD]}, "clients": [str], "asns": [str], "ips": [str],
        "cause": {"": lambda v: [fit(v[0], _conn), fit(v[1], _text)] if isinstance(v, list) and len(v) == 2 else BAD}},
    "places.json": {"days": {"": {"city!": str, "cc!": str, "country!": str, "lat!": NUM, "lon!": NUM, "region": _text, "tz": _text,
                                  "tzo": (NUM,), "seen": (_time,)}}},
    "peer-profiles.json": {"": lambda v: v if isinstance(v, list) and len(v) == 6 and isinstance(v[4], list) and
                           [_time(x) for x in v[:4]] == v[:4] and fit(v[5], NUM) == v[5] else BAD},
    "geo-cache.json": {"": _geo},
}


def load_json(path, default, keep=False):
    """keep=True: a file that's there but can't be used is copied aside, because the next save would replace it."""
    try:
        with open(path, encoding="utf-8-sig") as fh:      # Notepad can add a mark at the start
            d = json.load(fh)
        whole, shape = d, SHAPES.get(os.path.basename(path))
        if shape and d is not None:
            d = fit(d, shape)
        if d is not BAD and (default is None or isinstance(d, type(default))):
            if keep and d != whole:
                keep_damaged(path)
            return d
    except OSError:
        return default
    except Exception:
        pass
    if keep:
        keep_damaged(path)
    return default


def keep_damaged(path):
    try:
        shutil.copy2(path, "%s.damaged-%s" % (path, time.strftime("%Y%m%d-%H%M%S")))
    except OSError:
        pass


_save_lock = threading.Lock()


def save_json(path, obj):
    """Written next to the old file and swapped in once it's safely on the disk, so a crash or a power cut leaves either
    the old one or the new one. One at a time: a click and the engine can want to save the same file at once."""
    data = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    tmp = path + ".tmp"
    with _save_lock:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        for wait in (0.05, 0.2, 0.5, None):      # a virus scanner or OneDrive can hold the old file for a moment
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if wait is None:
                    raise
                time.sleep(wait)


def url_host(u):
    """scheme://host:port of an address, or None. Tracker addresses come from strangers' torrents: anything can be in them."""
    try:
        pu = urllib.parse.urlsplit(u)
        return "%s://%s%s" % (pu.scheme, pu.hostname or "?", ":%d" % pu.port if pu.port else "")
    except ValueError:
        return None


def number(v, default, low=0):
    """v as a finite number that isn't below low, else the default (an empty or half-typed box in Settings)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(v) or v < low or v > 1e15:
        return default
    return int(v) if v == int(v) else v


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


def bearing(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


DOC_NETS = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")]


def is_public(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if any(a.version == n.version and a in n for n in DOC_NETS):
        return False
    return a.is_global


def ip_hash(ip):
    return hashlib.sha1(("swarmscope:" + ip).encode()).hexdigest()[:12]


def many(n, one, more=None):
    """1 torrent, 2 torrents"""
    return "%s %s" % ("{:,}".format(n), one if n == 1 else more or one + "s")


def sentence(s):
    return s if s.startswith("qBittorrent") else s[:1].upper() + s[1:]


def mask_ip(ip):
    if not ip:
        return ""
    if ":" in ip:
        return ":".join(ip.split(":")[:2]) + ":xxxx:…"
    p = ip.split(".")
    return "%s.xxx.xxx.%s" % (p[0], p[-1]) if len(p) == 4 else ip


# Country info (name, continent, label point) from the bundled Natural Earth data.
COUNTRIES = {}


def load_countries():
    w = load_json(os.path.join(WEB, "world.json"), {"countries": []})
    # a few tiny territories share their parent's code (AU: Ashmore and Cartier Is., Indian Ocean Ter.): keep the
    # biggest shape under each code, so AU means Australia
    for c in sorted(w.get("countries", []), key=lambda c: c.get("a") or 0):
        if c.get("c") and len(c["c"]) == 2:
            COUNTRIES[c["c"]] = {"n": c["n"], "ct": c.get("ct"), "lx": c["lx"], "ly": c["ly"]}
    for c in w.get("countries", []):
        if c.get("c") in COUNTRIES and c["c"] != "AQ":   # nobody seeds from Antarctica, so it doesn't count
            km2 = sum(ring_km2(r) * (1 if i == 0 else -1) for poly in c["p"] for i, r in enumerate(poly))
            COUNTRIES[c["c"]]["km2"] = COUNTRIES[c["c"]].get("km2", 0) + max(0, km2)


def ring_km2(r):
    """Area on the sphere of one border ring [lon, lat, lon, lat, ...], in km²."""
    n, s = len(r) // 2, 0.0
    for i in range(n):
        j = (i + 1) % n
        d = math.radians(r[2 * j] - r[2 * i])
        d += -2 * math.pi if d > math.pi else 2 * math.pi if d < -math.pi else 0
        s += d * (2 + math.sin(math.radians(r[2 * i + 1])) + math.sin(math.radians(r[2 * j + 1])))
    return abs(s) * 6371.0088 ** 2 / 2


def land_pct(ccs):
    """Share of the world's land (without Antarctica) covered by these countries, in %."""
    total = sum(c.get("km2", 0) for c in COUNTRIES.values())
    return round(100 * sum(COUNTRIES.get(cc, {}).get("km2", 0) for cc in ccs) / total, 1) if total else 0.0


FLAG_INFO = {
    "D": "downloading: we're interested and they unchoked us",
    "d": "we're interested, but they choked us",
    "U": "uploading: they're interested and we unchoked them",
    "u": "they're interested, but we choked them",
    "K": "they unchoked us, but we're not interested",
    "?": "we unchoked them, but they're not interested",
    "O": "optimistic unchoke",
    "S": "peer is snubbed (sent nothing for a while)",
    "I": "incoming connection (they connected to us)",
    "E": "encrypted traffic (RC4 full stream)",
    "e": "encrypted handshake only",
    "H": "found through DHT",
    "X": "found through peer exchange (PEX)",
    "L": "found through local service discovery (LSD)",
    "P": "µTP transport (UDP)",
}

BAD_CLIENT_MARKS = ("xunlei", "thunder", "qqdownload", "baidu", "-xl", "-sd", "-xf", "-qd", "-bn", "dt/torrent",
                    "hp/torrent", "offline download")


def peer_source(flags):
    if "I" in flags:
        return "incoming"
    if "H" in flags:
        return "DHT"
    if "X" in flags:
        return "PEX"
    if "L" in flags:
        return "LSD"
    return "tracker"


def enc_level(flags):
    return 2 if "E" in flags else 1 if "e" in flags else 0


def os_guess(ttl):
    """Initial TTL family and hop count. 64 = Unix-like (Linux, macOS, Android, iOS), 128 = Windows, 255 = devices."""
    if not ttl:
        return None, None
    for init in (64, 128, 255):
        if ttl <= init:
            return init, init - ttl
    return None, None


def os_fingerprint(ttl, client="", pid="", mob=False, dc=False):
    """Best OS guess from TTL + client program + network type. Returns (label, confidence, reason)."""
    init, hops = os_guess(ttl)
    if not init:
        return None, None, None
    cl = (client or "").lower()
    pid = pid or ""
    if init == 255:
        return "Network device / BSD", "low", "TTL starts at 255: routers, firewalls, Solaris and some BSDs"
    if init == 128:
        return "Windows", "high", "TTL starts at 128, which is what Windows uses"
    why = "TTL starts at 64 (Unix-like)"
    if dc:
        return "Linux server", "high", why + " and it runs in a datacenter: seedboxes are almost always Linux"
    if mob or any(x in cl for x in ("flud", "libretorrent", "ttorrent", "android")):
        return "Android", "medium", why + " on a mobile network or Android client (iOS has no mainstream torrent apps)"
    if "folx" in cl or pid.startswith("-FX"):
        return "macOS", "high", why + " and Folx only exists on Mac"
    if any(x in cl for x in ("µtorrent", "μtorrent", "utorrent", "bittorrent")):
        return "macOS", "medium", why + " and µTorrent/BitTorrent have no current Linux version"
    if any(x in cl for x in ("rtorrent", "deluge", "aria2", "ktorrent", "libtorrent", "transmission-daemon")):
        return "Linux", "medium", why + " and this client is mostly run on Linux"
    if "transmission" in cl:
        return "macOS", "low", why + "; Transmission is the classic Mac client but also ships with Ubuntu"
    if "qbittorrent" in cl or "biglybt" in cl or "vuze" in cl:
        return "Linux", "low", why + "; this client runs on Linux and macOS, Linux is more common"
    return "Linux / Unix", "low", why


def decode_peer_id(pid):
    """Azureus-style '-qB4630-' -> client code 'qB', version '4.6.3.0'."""
    if not pid:
        return None
    pid = pid.strip()
    if len(pid) >= 8 and pid[0] == "-" and pid[7] == "-":
        return {"style": "Azureus", "code": pid[1:3], "version": ".".join(pid[3:7])}
    return {"style": "Shadow/other", "code": pid[:1], "version": pid[1:6]}


# --------------------------------------------------------------------------- qBittorrent


class QbError(Exception):
    pass


class QbRefused(QbError):
    """It answered, and it doesn't want this torrent."""


REJECTED_MSG = ("qBittorrent rejected the username or password. Seed the World stopped trying, so qBittorrent doesn't "
                "lock this PC out: set it up again, or enter the right login.")
BANNED_MSG = ("qBittorrent is blocking logins from this PC after too many wrong passwords. Restart qBittorrent to "
              "lift the block, or wait up to an hour.")


STRANGE_MSG = ("The program at %s sent something Seed the World can't read. Is that address really qBittorrent's Web UI? "
               "Check the port in qBittorrent > Options > Web UI.")
QB_LISTS = {"torrents/files": dict, "torrents/trackers": dict, "torrents/pieceStates": int, "app/networkInterfaceList": dict}
QB_NUM = frozenset("""rid added_on availability completion_on dl_limit dl_speed dlspeed downloaded eta num_complete num_incomplete
    num_leechs num_leeches num_seeds num_peers port progress ratio seeding_time size total_size up_speed uploaded upspeed status
    dl_info_speed up_info_speed dl_info_data up_info_data alltime_dl alltime_ul dht_nodes free_space_on_disk dl_rate_limit
    up_rate_limit total_peer_connections alt_dl_limit alt_up_limit listen_port encryption web_ui_port piece_size""".split())
QB_STR = frozenset("""name state save_path category client peer_id_client flags ip country country_code connection connection_status
    url msg global_ratio last_external_address_v4 last_external_address_v6 current_interface_name current_network_interface
    web_ui_address bypass_auth_subnet_whitelist banned_IPs shadowbanned_IPs""".split())


def qb_fields(d):
    """One torrent, peer or settings list from qBittorrent, without the values that aren't of the right kind."""
    return {k: v for k, v in d.items() if (type(v) in (int, float) and abs(v) < 1e19 if k in QB_NUM else
                                           isinstance(v, str) if k in QB_STR else True)}


def qb_clean(name, d):
    """What qBittorrent answered, in the shape the rest of the app counts on. None if it's something else altogether: another
    program at that address, or a server that only looks like qBittorrent."""
    if name in QB_LISTS:
        kind = QB_LISTS[name]
        return [qb_fields(x) if kind is dict else x for x in d if type(x) is kind] if isinstance(d, list) else None
    if not isinstance(d, dict):
        return None
    if name in ("sync/maindata", "sync/torrentPeers"):
        if "rid" not in d:
            return None
        d = qb_fields(d)
        for k in ("torrents", "peers"):
            if k in d:
                d[k] = {h: qb_fields(x) for h, x in d[k].items() if isinstance(x, dict)} if isinstance(d[k], dict) else {}
        for k in ("torrents_removed", "peers_removed"):
            if k in d:
                d[k] = [x for x in d[k] if isinstance(x, str)] if isinstance(d[k], list) else []
        if "server_state" in d:
            d["server_state"] = qb_fields(d["server_state"]) if isinstance(d["server_state"], dict) else {}
        return d
    if name == "rss/rules":
        return {k: v for k, v in d.items() if isinstance(v, dict)}
    return d if name == "rss/items" else qb_fields(d)      # feeds and folders can have any name


class QBittorrent:
    demo = False

    def __init__(self, url, user=None, password=None):
        self.url = url.rstrip("/")
        self.user, self.password = user, password
        self.jar = http.cookiejar.CookieJar()
        handlers = [urllib.request.HTTPCookieProcessor(self.jar)]
        if urllib.parse.urlsplit(self.url).scheme == "https" and \
                urllib.parse.urlsplit(self.url).hostname in ("127.0.0.1", "localhost", "::1"):
            import ssl  # qBittorrent's HTTPS Web UI on this PC usually has a self-made certificate
            ctx = ssl.create_default_context()
            ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        self.opener = urllib.request.build_opener(*handlers)
        self.calls = 0
        self.bytes = 0
        self.lat = collections.deque(maxlen=300)
        # qBittorrent bans this PC for an hour after 5 wrong logins, which would also lock the user's browser out.
        # So a rejected login is never sent again (new credentials make a new object), and a ban waits it out.
        self.refused, self.banned_until = None, 0.0

    def _req(self, path, data=None):
        req = urllib.request.Request(self.url + path, data=data, headers={"Referer": self.url, "Origin": self.url})
        t0 = time.perf_counter()
        with self.opener.open(req, timeout=8) as r:
            body = r.read()
        self.lat.append((time.perf_counter() - t0) * 1000)
        self.calls += 1
        self.bytes += len(body)
        return body

    def login(self):
        if not self.user:
            raise QbError("qBittorrent asked for a login. Start Seed the World with --user and --password "
                          "(or set QBIT_USER / QBIT_PASSWORD), or tick 'Bypass authentication for clients on "
                          "localhost' in qBittorrent's Web UI options.")
        if self.refused:
            raise QbError(self.refused)
        if ticking() < self.banned_until:
            raise QbError(BANNED_MSG)
        data = urllib.parse.urlencode({"username": self.user, "password": self.password or ""}).encode()
        try:
            body = self._req("/api/v2/auth/login", data)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                self.refused = REJECTED_MSG
                raise QbError(REJECTED_MSG)
            if e.code != 403:
                raise QbError("qBittorrent answered HTTP %d for the login" % e.code)
            self.banned_until = ticking() + 300
            raise QbError(BANNED_MSG)
        except (OSError, http.client.HTTPException):      # it's closing, or it hangs
            raise QbError("Can't reach the qBittorrent Web UI at %s." % self.url)
        reply = body.strip().lower()
        if b"banned" in reply:
            self.banned_until = ticking() + 300
            raise QbError(BANNED_MSG)
        if reply and not reply.startswith(b"ok"):  # "Ok." before 5.2, an empty 204 reply from 5.2 on, "Fails." if wrong
            self.refused = REJECTED_MSG
            raise QbError(REJECTED_MSG)

    def call(self, name, params=None, raw=False):
        path = "/api/v2/" + name + ("?" + urllib.parse.urlencode(params) if params else "")
        body = b""
        for attempt in (0, 1):
            try:
                body = self._req(path)
                break
            except urllib.error.HTTPError as e:
                if e.code in (401, 403) and attempt == 0:
                    self.login()
                    continue
                if e.code == 404:
                    raise QbError("not found: " + name)
                raise QbError("qBittorrent answered HTTP %d for %s" % (e.code, name))
            except (OSError, http.client.HTTPException):
                raise QbError("Can't reach the qBittorrent Web UI at %s. Is qBittorrent running, with Options > "
                              "Web UI > 'Web User Interface (Remote control)' ticked?" % self.url)
        if raw:
            return body.decode("utf-8", "replace")
        try:
            d = qb_clean(name, json.loads(body.decode("utf-8")))
        except (ValueError, RecursionError):
            d = None
        if d is None:
            raise QbError(STRANGE_MSG % self.url)
        return d

    def version(self):
        v = self.call("app/version", raw=True).strip()
        if not re.match(r"v?\d+\.\d", v):      # every web page answers something
            raise QbError(STRANGE_MSG % self.url)
        return v

    def post(self, name, data):
        body = urllib.parse.urlencode(data).encode()
        for attempt in (0, 1):
            try:
                return self._req("/api/v2/" + name, body)
            except urllib.error.HTTPError as e:
                if e.code in (401, 403) and attempt == 0:
                    self.login()
                    continue
                if e.code in (404, 405):
                    raise QbError("not found: " + name)
                raise QbError("qBittorrent answered HTTP %d for %s" % (e.code, name))
            except (OSError, http.client.HTTPException):
                raise QbError("Can't reach the qBittorrent Web UI at %s." % self.url)

    def _either(self, new, old, hashes):
        try:  # qBittorrent 5 (Web API 2.11) renamed pause/resume to stop/start
            self.post(new, {"hashes": "|".join(hashes)})
        except QbError as e:
            if "not found" not in str(e):
                raise
            self.post(old, {"hashes": "|".join(hashes)})

    def stop(self, hashes):
        self._either("torrents/stop", "torrents/pause", hashes)

    def start(self, hashes):
        self._either("torrents/start", "torrents/resume", hashes)

    def ban(self, keys):
        self.post("transfer/banPeers", {"peers": "|".join(keys)})

    # -- writes used by Plus (Peer Guard, automation)
    def set_prefs(self, d):
        self.post("app/setPreferences", {"json": json.dumps(d)})

    def ban_ips(self, ips):
        """Add addresses to qBittorrent's manual ban list without needing them to be connected."""
        cur = (self.call("app/preferences") or {}).get("banned_IPs") or ""
        have = [x.strip() for x in cur.replace(";", "\n").splitlines() if x.strip()]
        known = set(have)
        add = [ip for ip in ips if ip not in known]
        if add:
            self.set_prefs({"banned_IPs": "\n".join(have + add)})
        return len(add)

    def unban(self, ips):
        cur = (self.call("app/preferences") or {}).get("banned_IPs") or ""
        have = [x.strip() for x in cur.replace(";", "\n").splitlines() if x.strip()]
        gone = set(ips)
        keep = [x for x in have if x not in gone]
        if len(keep) != len(have):
            self.set_prefs({"banned_IPs": "\n".join(keep)})
        return len(have) - len(keep)

    def alt_speed(self, on):
        cur = self.call("transfer/speedLimitsMode", raw=True).strip() == "1"
        if cur != bool(on):
            self.post("transfer/toggleSpeedLimitsMode", {})
        return cur

    def add_torrent(self, data=None, filename=None, urls=None):
        refused = lambda b: b.strip().lower().startswith(b"fail")      # it answers 200 "Fails." when it can't use the torrent
        if urls:
            if refused(self.post("torrents/add", {"urls": urls})):
                raise QbRefused("qBittorrent refused it")
            return
        bnd = "----SeedTheWorld%d" % random.randint(10 ** 8, 10 ** 9)
        body = ("--%s\r\nContent-Disposition: form-data; name=\"torrents\"; filename=\"%s\"\r\n"
                "Content-Type: application/x-bittorrent\r\n\r\n" % (bnd, (filename or "file.torrent").replace('"', ""))
                ).encode() + data + ("\r\n--%s--\r\n" % bnd).encode()
        req = urllib.request.Request(self.url + "/api/v2/torrents/add", data=body, headers={
            "Content-Type": "multipart/form-data; boundary=" + bnd, "Referer": self.url, "Origin": self.url})
        for attempt in (0, 1):
            try:
                with self.opener.open(req, timeout=15) as r:
                    if refused(r.read(4096)):
                        raise QbRefused("qBittorrent refused it")
                return
            except urllib.error.HTTPError as e:
                if e.code in (401, 403) and attempt == 0:
                    self.login()
                    continue
                raise (QbRefused if e.code in (400, 409, 413, 415, 422) else QbError)("qBittorrent refused the torrent (HTTP %d)." % e.code)
            except (urllib.error.URLError, socket.timeout, OSError):
                raise QbError("Can't reach the qBittorrent Web UI at %s." % self.url)

    def set_location(self, hashes, path):
        self.post("torrents/setLocation", {"hashes": "|".join(hashes), "location": path})

    def files(self, h):
        return self.call("torrents/files", {"hash": h})

    def trackers_of(self, h):
        return self.call("torrents/trackers", {"hash": h})

    def rss_rules(self):
        return self.call("rss/rules")

    def rss_set_rule(self, name, rule):
        self.post("rss/setRule", {"ruleName": name, "ruleDef": json.dumps(rule)})

    def rss_remove_rule(self, name):
        self.post("rss/removeRule", {"ruleName": name})

    def rss_feeds(self):
        return self.call("rss/items", {"withData": "false"})

    def rss_add_feed(self, url):
        self.post("rss/addFeed", {"url": url, "path": ""})


# --------------------------------------------------------------------------- enrichment


GEO_FIELDS = ("status,message,query,continent,continentCode,country,countryCode,region,regionName,city,zip,lat,lon,"
              "timezone,offset,isp,org,as,asname,mobile,proxy,hosting")


class IpApiGeo:
    """ip-api.com batch lookups (free tier: 15 batches of 100 IPs per minute). Results are cached on disk."""

    def __init__(self):
        self.wait_until = self.own_wait = 0
        self.remaining = None

    def lookup(self, ips, patient=True):
        if ticking() < self.wait_until:
            if not patient:
                raise OSError("too many lookups this minute")
            time.sleep(max(0, self.wait_until - ticking()))
        body = json.dumps([{"query": ip} for ip in ips]).encode()
        req = urllib.request.Request("http://ip-api.com/batch?fields=" + GEO_FIELDS, data=body,
                                     headers={"Content-Type": "application/json", "User-Agent": "SeedTheWorld/" + VERSION})
        with urllib.request.urlopen(req, timeout=10) as r:
            rl, ttl = r.headers.get("X-Rl"), r.headers.get("X-Ttl")
            res = json.loads(r.read().decode("utf-8"))
        try:
            self.remaining = int(rl)
            if self.remaining <= 0:
                self.wait_until = ticking() + int(ttl or 60) + 1
        except (TypeError, ValueError):
            pass
        return {d.get("query"): d for d in res if isinstance(d, dict)}

    @staticmethod
    def _ask(host, path, tls):
        """(answer, seconds to wait, this PC's address on the adapter the question left by). Goes straight out, without
        the system proxy: a proxy's address says nothing about torrents."""
        c = (http.client.HTTPSConnection if tls else http.client.HTTPConnection)(host, timeout=5)
        try:
            c.request("GET", path, headers={"User-Agent": "SeedTheWorld/" + VERSION, "Cache-Control": "no-cache"})
            via = c.sock.getsockname()[0]
            r = c.getresponse()
            body = r.read(20000).decode("utf-8", "replace")
            if r.status != 200:
                return None, int(r.getheader("X-Ttl") or 60) if r.status == 429 else 0, via
            return body, 0, via
        finally:
            c.close()

    def own(self):
        """This PC's public address, with "_via": the local address of the adapter it was asked through. ip-api.com refuses
        busy addresses, and a VPN server shares one between many people, so there are two others to ask."""
        if ticking() >= self.own_wait:
            try:
                body, wait, via = self._ask("ip-api.com", "/json/?fields=" + GEO_FIELDS, False)
                if wait:
                    self.own_wait = ticking() + min(wait, 300) + 1
                d = json.loads(body) if body else {}
                if d.get("status") == "success" and d.get("query"):
                    return dict(d, _via=via)
            except (OSError, ValueError, http.client.HTTPException, AttributeError):
                pass
        for host in ("checkip.amazonaws.com", "api.ipify.org"):
            try:
                body, _, via = self._ask(host, "/", True)
                ip = str(ipaddress.ip_address((body or "").strip()))
                return {"status": "success", "query": ip, "_via": via, "_plain": True}
            except (OSError, ValueError, http.client.HTTPException):
                pass
        raise OSError("no service could tell this PC's public address")


class Pinger:
    """ICMP echo through Windows' IcmpSendEcho (no admin rights needed), or the system ping elsewhere.
    Falls back to timing a TCP connect to the peer's listening port."""

    def __init__(self):
        self.win = sys.platform == "win32"
        if self.win:
            class IPOPT(ctypes.Structure):
                _fields_ = [("Ttl", ctypes.c_ubyte), ("Tos", ctypes.c_ubyte), ("Flags", ctypes.c_ubyte),
                            ("OptionsSize", ctypes.c_ubyte), ("OptionsData", ctypes.c_void_p)]

            class REPLY(ctypes.Structure):
                _fields_ = [("Address", ctypes.c_ulong), ("Status", ctypes.c_ulong), ("RoundTripTime", ctypes.c_ulong),
                            ("DataSize", ctypes.c_ushort), ("Reserved", ctypes.c_ushort), ("Data", ctypes.c_void_p),
                            ("Options", IPOPT)]
            self.REPLY = REPLY
            self.lib = ctypes.windll.iphlpapi
            self.lib.IcmpCreateFile.restype = ctypes.c_void_p
            self.lib.IcmpCloseHandle.argtypes = [ctypes.c_void_p]
            self.lib.IcmpSendEcho.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ushort,
                                              ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
            self.lib.IcmpSendEcho.restype = ctypes.c_ulong

    def icmp(self, ip, timeout_ms=1500):
        if ":" in ip:
            return None
        if self.win:
            h = self.lib.IcmpCreateFile()
            try:
                payload = b"SeedTheWorld-ping-SeedTheWorld!!"
                buf = ctypes.create_string_buffer(ctypes.sizeof(self.REPLY) + len(payload) + 64)
                addr = struct.unpack("=L", socket.inet_aton(ip))[0]
                t0 = time.perf_counter()
                n = self.lib.IcmpSendEcho(h, addr, payload, len(payload), None, buf, len(buf), timeout_ms)
                wall = (time.perf_counter() - t0) * 1000
                if n:
                    rep = self.REPLY.from_buffer(buf)
                    if rep.Status == 0:
                        rtt = float(rep.RoundTripTime) if rep.RoundTripTime else round(wall, 1)
                        return {"rtt": rtt, "ttl": int(rep.Options.Ttl), "method": "icmp"}
                return None
            finally:
                self.lib.IcmpCloseHandle(h)
        try:
            out = subprocess.run(["ping", "-c", "1", "-W", "2", ip], capture_output=True, text=True, timeout=4).stdout
        except Exception:
            return None
        m = re.search(r"ttl=(\d+).*time=([\d.]+)", out)
        return {"rtt": float(m.group(2)), "ttl": int(m.group(1)), "method": "icmp"} if m else None

    def ping(self, ip, port, incoming):
        r = self.icmp(ip)
        if r:
            return r
        if port and not incoming:
            try:
                t0 = time.perf_counter()
                s = socket.create_connection((ip, int(port)), timeout=1.5)
                ms = (time.perf_counter() - t0) * 1000
                s.close()
                return {"rtt": round(ms, 1), "ttl": None, "method": "tcp"}
            except OSError:
                pass
        return {"rtt": None, "ttl": None, "method": "timeout"}


class DnsRecord(ctypes.Structure):
    _fields_ = [("next", ctypes.c_void_p), ("name", ctypes.c_wchar_p), ("type", ctypes.c_ushort), ("size", ctypes.c_ushort),
                ("flags", ctypes.c_uint32), ("ttl", ctypes.c_uint32), ("reserved", ctypes.c_uint32), ("ptr", ctypes.c_wchar_p)]


def rdns_lookup(ip):
    """The name an address has in DNS, or None. On Windows this asks DNS itself: gethostbyaddr() turns "localhost", which
    some providers put there, into this PC's own name, and can ask the peer's own PC (NetBIOS) when DNS has no name."""
    try:
        if sys.platform == "win32":
            name, rec, dns = "", ctypes.c_void_p(), ctypes.WinDLL("dnsapi")
            # 12 = PTR. 0x40 no hosts file, 0x80 no NetBIOS, 0x800 no multicast
            if dns.DnsQuery_W(ctypes.c_wchar_p(ipaddress.ip_address(ip).reverse_pointer), 12, 0x40 | 0x80 | 0x800, None,
                              ctypes.byref(rec), None) or not rec:
                return None
            at = rec.value
            while at and not name:
                r = DnsRecord.from_address(at)
                name, at = (r.ptr or "") if r.type == 12 else "", r.next
            dns.DnsFree(rec, 1)
        else:
            name = socket.gethostbyaddr(ip)[0]
    except (OSError, UnicodeError, ValueError):
        return None
    name = name.strip().rstrip(".")
    if "." not in name or name.lower().startswith("localhost.") or name.lower() == socket.gethostname().lower():
        return None      # not a name on the internet
    return name


# --------------------------------------------------------------------------- demo world

DEMO_CITIES = [
    # name, region, cc, lat, lon, utc offset (h)
    ("Montreal", "QC", "CA", 45.50, -73.57, -5), ("Toronto", "ON", "CA", 43.65, -79.38, -5),
    ("Vancouver", "BC", "CA", 49.28, -123.12, -8), ("Laval", "QC", "CA", 45.61, -73.71, -5),
    ("Quebec City", "QC", "CA", 46.81, -71.21, -5), ("Calgary", "AB", "CA", 51.05, -114.07, -7),
    ("New York", "NY", "US", 40.71, -74.01, -5), ("Ashburn", "VA", "US", 39.04, -77.49, -5),
    ("Atlanta", "GA", "US", 33.75, -84.39, -5), ("Chicago", "IL", "US", 41.88, -87.63, -6),
    ("Dallas", "TX", "US", 32.78, -96.80, -6), ("Houston", "TX", "US", 29.76, -95.37, -6),
    ("Denver", "CO", "US", 39.74, -104.99, -7), ("Los Angeles", "CA", "US", 34.05, -118.24, -8),
    ("Seattle", "WA", "US", 47.61, -122.33, -8), ("Miami", "FL", "US", 25.76, -80.19, -5),
    ("Nashville", "TN", "US", 36.16, -86.78, -6), ("Boston", "MA", "US", 42.36, -71.06, -5),
    ("Mexico City", "CMX", "MX", 19.43, -99.13, -6), ("Monterrey", "NLE", "MX", 25.69, -100.32, -6),
    ("Bogotá", "DC", "CO", 4.71, -74.07, -5), ("Palmira", "VAC", "CO", 3.54, -76.30, -5),
    ("Lima", "LIM", "PE", -12.05, -77.04, -5), ("Arequipa", "ARE", "PE", -16.41, -71.54, -5),
    ("Santiago", "RM", "CL", -33.45, -70.67, -3), ("Valparaíso", "VS", "CL", -33.05, -71.62, -3),
    ("Buenos Aires", "C", "AR", -34.60, -58.38, -3), ("Bahía Blanca", "B", "AR", -38.72, -62.27, -3),
    ("São Paulo", "SP", "BR", -23.55, -46.63, -3), ("Rio de Janeiro", "RJ", "BR", -22.91, -43.17, -3),
    ("Porto Alegre", "RS", "BR", -30.03, -51.23, -3), ("Presidente Prudente", "SP", "BR", -22.12, -51.39, -3),
    ("Montevideo", "MO", "UY", -34.90, -56.16, -3), ("Asunción", "ASU", "PY", -25.26, -57.58, -3),
    ("London", "ENG", "GB", 51.51, -0.13, 0), ("Manchester", "ENG", "GB", 53.48, -2.24, 0),
    ("Plymouth", "ENG", "GB", 50.38, -4.14, 0), ("Romford", "ENG", "GB", 51.58, 0.18, 0),
    ("Dublin", "L", "IE", 53.35, -6.26, 0), ("Paris", "IDF", "FR", 48.86, 2.35, 1),
    ("Lyon", "ARA", "FR", 45.76, 4.84, 1), ("Marseille", "PAC", "FR", 43.30, 5.37, 1),
    ("Roubaix", "HDF", "FR", 50.69, 3.17, 1), ("Madrid", "MD", "ES", 40.42, -3.70, 1),
    ("A Coruña", "GA", "ES", 43.36, -8.41, 1), ("Barcelona", "CT", "ES", 41.39, 2.17, 1),
    ("Lisbon", "11", "PT", 38.72, -9.14, 0), ("Amsterdam", "NH", "NL", 52.37, 4.90, 1),
    ("Haarlem", "NH", "NL", 52.38, 4.64, 1), ("Groningen", "GR", "NL", 53.22, 6.57, 1),
    ("Brussels", "BRU", "BE", 50.85, 4.35, 1), ("Frankfurt", "HE", "DE", 50.11, 8.68, 1),
    ("Berlin", "BE", "DE", 52.52, 13.40, 1), ("Falkenstein", "SN", "DE", 50.48, 12.37, 1),
    ("Munich", "BY", "DE", 48.14, 11.58, 1), ("Zurich", "ZH", "CH", 47.38, 8.54, 1),
    ("Milan", "25", "IT", 45.46, 9.19, 1), ("Rome", "62", "IT", 41.90, 12.50, 1),
    ("Vienna", "9", "AT", 48.21, 16.37, 1), ("Prague", "10", "CZ", 50.08, 14.44, 1),
    ("Warsaw", "14", "PL", 52.23, 21.01, 1), ("Rybnik", "24", "PL", 50.10, 18.55, 1),
    ("Budapest", "BU", "HU", 47.50, 19.04, 1), ("Bratislava", "BL", "SK", 48.15, 17.11, 1),
    ("Bucharest", "B", "RO", 44.43, 26.10, 2), ("Athens", "I", "GR", 37.98, 23.73, 2),
    ("Stockholm", "AB", "SE", 59.33, 18.07, 1), ("Gothenburg", "O", "SE", 57.71, 11.97, 1),
    ("Helsingborg", "M", "SE", 56.05, 12.69, 1), ("Oslo", "03", "NO", 59.91, 10.75, 1),
    ("Copenhagen", "84", "DK", 55.68, 12.57, 1), ("Helsinki", "18", "FI", 60.17, 24.94, 2),
    ("Vilnius", "VL", "LT", 54.69, 25.28, 2), ("Riga", "RIX", "LV", 56.95, 24.11, 2),
    ("Kyiv", "30", "UA", 50.45, 30.52, 2), ("Lviv", "46", "UA", 49.84, 24.03, 2),
    ("Istanbul", "34", "TR", 41.01, 28.98, 3), ("Ankara", "06", "TR", 39.93, 32.86, 3),
    ("Moscow", "MOW", "RU", 55.76, 37.62, 3), ("Novosibirsk", "NVS", "RU", 55.03, 82.92, 7),
    ("Tel Aviv", "TA", "IL", 32.09, 34.78, 2), ("Cairo", "C", "EG", 30.04, 31.24, 2),
    ("Casablanca", "06", "MA", 33.57, -7.59, 1), ("Lagos", "LA", "NG", 6.52, 3.38, 1),
    ("Nairobi", "30", "KE", -1.29, 36.82, 3), ("Johannesburg", "GP", "ZA", -26.20, 28.05, 2),
    ("Pretoria", "GP", "ZA", -25.75, 28.19, 2), ("Dubai", "DU", "AE", 25.20, 55.27, 4),
    ("Mumbai", "MH", "IN", 19.08, 72.88, 5.5), ("New Delhi", "DL", "IN", 28.61, 77.21, 5.5),
    ("Bengaluru", "KA", "IN", 12.97, 77.59, 5.5), ("Singapore", "01", "SG", 1.35, 103.82, 8),
    ("Kuala Lumpur", "14", "MY", 3.14, 101.69, 8), ("Bangkok", "10", "TH", 13.76, 100.50, 7),
    ("Hanoi", "HN", "VN", 21.03, 105.85, 7), ("Manila", "NCR", "PH", 14.60, 120.98, 8),
    ("Jakarta", "JK", "ID", -6.21, 106.85, 7), ("Hong Kong", "HK", "HK", 22.32, 114.17, 8),
    ("Taipei", "TPE", "TW", 25.03, 121.57, 8), ("Seoul", "11", "KR", 37.57, 126.98, 9),
    ("Seongnam", "41", "KR", 37.42, 127.13, 9), ("Tokyo", "13", "JP", 35.68, 139.69, 9),
    ("Osaka", "27", "JP", 34.69, 135.50, 9), ("Kurashiki", "33", "JP", 34.58, 133.77, 9),
    ("Sydney", "NSW", "AU", -33.87, 151.21, 11), ("Melbourne", "VIC", "AU", -37.81, 144.96, 11),
    ("Adelaide", "SA", "AU", -34.93, 138.60, 10.5), ("Perth", "WA", "AU", -31.95, 115.86, 8),
    ("Auckland", "AUK", "NZ", -36.85, 174.76, 13), ("Christchurch", "CAN", "NZ", -43.53, 172.64, 13),
    ("Reykjavík", "1", "IS", 64.15, -21.94, 0),
]

DEMO_ISPS = {
    "CA": [("Bell Canada", 577), ("Videotron Ltee", 5769), ("Rogers Communications", 812), ("TELUS Communications", 852)],
    "US": [("Comcast Cable Communications", 7922), ("Charter Communications", 20115), ("Verizon Fios", 701),
           ("AT&T Services", 7018), ("Cox Communications", 22773)],
    "GB": [("British Telecommunications", 2856), ("Virgin Media", 5089), ("Sky UK", 5607)],
    "FR": [("Orange S.A.", 3215), ("Free SAS", 12322), ("SFR SA", 15557), ("Bouygues Telecom", 5410)],
    "DE": [("Deutsche Telekom AG", 3320), ("Vodafone GmbH", 3209), ("Telefonica Germany", 6805)],
    "BR": [("Claro NXT", 28573), ("Vivo (Telefonica Brasil)", 18881), ("TIM SA", 26615)],
    "NL": [("KPN B.V.", 1136), ("Ziggo B.V.", 33915)], "ES": [("Telefonica de Espana", 3352), ("Vodafone Spain", 12430)],
    "IT": [("Telecom Italia", 3269), ("Fastweb SpA", 12874)], "PL": [("Orange Polska", 5617), ("UPC Polska", 6830)],
    "SE": [("Telia Company", 3301), ("Com Hem AB", 39651)], "JP": [("NTT Communications", 4713), ("KDDI Corporation", 2516)],
    "KR": [("Korea Telecom", 4766), ("SK Broadband", 9318)], "AU": [("Telstra Corporation", 1221), ("TPG Telecom", 7545)],
    "IN": [("Reliance Jio Infocomm", 55836), ("Bharti Airtel", 9498)], "RU": [("Rostelecom", 12389), ("MTS PJSC", 8359)],
}
DEMO_HOSTING = [("Hetzner Online GmbH", 24940, "your-server.example"), ("OVH SAS", 16276, "ip-net.example"),
                ("DigitalOcean, LLC", 14061, "do.example"), ("Leaseweb Netherlands B.V.", 60781, "leaseweb.example"),
                ("Contabo GmbH", 51167, "contaboserver.example"), ("Scaleway", 12876, "poneytelecom.example")]
DEMO_VPN = [("Datacamp Limited", 60068), ("M247 Europe SRL", 9009), ("Packethub S.A.", 207137), ("Tefincom S.A.", 136787)]
DEMO_CLIENTS = [  # client, peer id prefix, initial TTL, weight
    ("qBittorrent 5.0.3", "-qB5030-", 128, 26), ("qBittorrent 4.6.7", "-qB4670-", 64, 14),
    ("µTorrent 3.6.0", "-UT360S-", 128, 12), ("libtorrent (Rasterbar) 2.0.10", "-LT20A0-", 64, 9),
    ("Transmission 4.0.6", "-TR4060-", 64, 11), ("Deluge 2.1.1", "-DE211s-", 64, 6),
    ("BitTorrent 7.11.0", "-BT7B00-", 128, 5), ("Tixati 3.29", "TIX0329-", 128, 3),
    ("BiglyBT 3.7.0.0", "-BI3700-", 128, 3), ("rTorrent 0.10.0/0.16.0", "-lt0G00-", 64, 4),
    ("Vuze 5.7.7.0", "-AZ5770-", 128, 2), ("aria2/1.37.0", "A2-1-37-0-", 64, 2), ("Xunlei 0.0.1.2", "-XL0012-", 128, 1),
]
DEMO_TORRENTS = [  # name, size, progress, share ratio, days seeded
    ("debian-13.2.0-amd64-netinst.iso", 754974720, 0.62, 0.41, 0),
    ("ubuntu-24.04.3-desktop-amd64.iso", 6202245120, 1.0, 19.2, 128),
    ("Big Buck Bunny (2008) 4K 60fps", 3650722201, 0.93, 1.3, 0),
    ("archlinux-2026.12.01-x86_64.iso", 1288490188, 0.31, 0.1, 0),
    ("Sintel (2010) 4K Open Movie", 4831838208, 1.0, 33.5, 214),
    ("LibreOffice_25.8.3_Win_x86-64.msi", 362283008, 0.08, 0.0, 0),
    ("Blender.Open.Movies.Collection.2026 [PRIVATE]", 9663676416, 1.0, 0.35, 0.2),
    ("Ubuntu 24.04.3 Desktop amd64 [mirror]", 6202245120, 0.17, 0.0, 0),
]
# swarm sizes (seeds, downloaders) so the demo shows every torrent-health grade; the rest get big swarms
DEMO_SWARMS = {"Sintel (2010) 4K Open Movie": (1, 4), "LibreOffice_25.8.3_Win_x86-64.msi": (3, 40),
               "archlinux-2026.12.01-x86_64.iso": (9, 120), "debian-13.2.0-amd64-netinst.iso": (28, 300),
               "Ubuntu 24.04.3 Desktop amd64 [mirror]": (0, 6)}


class DemoWorld:
    """Simulates qBittorrent, the geo service, rDNS and ping so the whole dashboard runs with nothing installed.
    Every address comes from the reserved documentation ranges, so no real person's IP ever appears."""
    demo = True

    def __init__(self):
        self.r = random.Random(1234)
        self.t_last = now()
        self.rid = 0
        self.ipinfo = {}
        self.used = set()
        self.torrents = {}
        self.peers = {}
        self.pieces = {}
        self.vpn_up = True
        self.stopped = set()
        self.banned = set()
        for i, (name, size, prog, ratio, days) in enumerate(DEMO_TORRENTS):
            h = hashlib.sha1(name.encode()).hexdigest()
            psize = 1 << 20 if size < 2e9 else 4 << 20
            n = max(1, size // psize)
            self.pieces[h] = [2 if self.r.random() < prog else 0 for _ in range(n)]
            self.torrents[h] = {"name": name, "size": size, "total_size": size, "piece_size": psize,
                                "added_on": int(now() - 86400 * (3 + i * 7)), "num_complete": self.r.randint(80, 900),
                                "num_incomplete": self.r.randint(20, 500), "ratio": ratio,
                                "uploaded": int(size * ratio), "downloaded": int(size * prog),
                                "seeding_time": int(86400 * days + self.r.uniform(0, 80000)) if prog >= 1 else 0,
                                "category": "demo", "availability": 0, "private": "PRIVATE" in name,
                                "save_path": "D:\\Downloads\\"}
            if name in DEMO_SWARMS:
                self.torrents[h].update(num_complete=DEMO_SWARMS[name][0], num_incomplete=DEMO_SWARMS[name][1],
                                        _dead=DEMO_SWARMS[name][0] == 0)
            self.peers[h] = {}
            for _ in range(self.r.randint(12, 26) if prog < 1 else self.r.randint(6, 14)):
                self._add_peer(h)
        self.alltime_ul = 742 * 2 ** 30
        self.alltime_dl = 512 * 2 ** 30
        self.sess_dl = 0
        self.sess_ul = 0
        self.prefs_over, self.alt = {}, False
        self.rss = {"Open movies 4K": {"enabled": True, "mustContain": "4K", "mustNotContain": "cam",
                                       "affectedFeeds": ["https://feeds.example.org/open-movies.xml"], "savePath": ""}}
        self.feeds = {"open-movies": "https://feeds.example.org/open-movies.xml"}

    def _ip(self, v6=False):
        while True:
            if v6:
                ip = "2001:db8:%x:%x::%x" % (self.r.randint(1, 0xffff), self.r.randint(1, 0xffff), self.r.randint(1, 0xfff))
            else:
                ip = "%s.%d" % (self.r.choice(["192.0.2", "198.51.100", "203.0.113"]), self.r.randint(1, 254))
            if ip not in self.used:
                self.used.add(ip)
                return ip

    def _add_peer(self, h):
        r = self.r
        if len(self.used) > 740:
            self.used = set(ip for t in self.peers.values() for ip in (p["ip"] for p in t.values()))
        v6 = r.random() < 0.06
        ip = self._ip(v6)
        old = self.ipinfo.get(ip)
        # after hours the address pool wraps: a reused address keeps its first city, like a real one would
        city = next((c for c in DEMO_CITIES if old and c[0] == old.get("city") and c[2] == old.get("countryCode")),
                    None) or r.choice(DEMO_CITIES)
        kind = r.choices(["res", "mob", "dc", "vpn"], [70, 5, 12, 13])[0]
        dashed = ip.replace(".", "-").replace(":", "-")
        if kind == "dc":
            isp, asn, dom = r.choice(DEMO_HOSTING)
            host = "static.%s.%s" % (dashed, dom)
        elif kind == "vpn":
            isp, asn = r.choice(DEMO_VPN)
            host = None if r.random() < 0.6 else "unn-%s.vpn-exit.example" % dashed
        else:
            isp, asn = r.choice(DEMO_ISPS.get(city[2], [("%s Telecom" % city[2], r.randint(1000, 64000))]))
            host = None if r.random() < 0.25 else "%s.%s.dyn.%s.example" % (
                dashed, city[0].lower().replace(" ", ""), isp.split()[0].lower().strip(","))
        client, pid, ttl0, _ = r.choices(DEMO_CLIENTS, [c[3] for c in DEMO_CLIENTS])[0]
        if kind in ("dc", "mob") or (ttl0 == 128 and r.random() < 0.12):
            ttl0 = 64
        self.ipinfo[ip] = {
            "status": "success", "query": ip, "country": COUNTRIES.get(city[2], {}).get("n", city[2]),
            "countryCode": city[2], "region": city[1], "regionName": city[1], "city": city[0], "zip": "",
            "lat": city[3] + r.uniform(-0.12, 0.12), "lon": city[4] + r.uniform(-0.12, 0.12),
            "timezone": "UTC%+g" % city[5], "offset": int(city[5] * 3600), "isp": isp, "org": isp,
            "as": "AS%d %s" % (asn, isp), "asname": isp.upper().replace(" ", "-")[:20], "mobile": kind == "mob",
            "proxy": kind == "vpn", "hosting": kind in ("dc", "vpn"), "_host": host, "_ttl0": ttl0,
            "_icmp": r.random() < 0.8,
        }
        watch = kind == "dc" and r.random() < 0.35
        seed = not watch and r.random() < (0.45 if self.torrents[h]["size"] > 3e9 else 0.35) and \
            not self.torrents[h].get("_dead")
        flags = []
        enc = r.random()
        if r.random() < 0.6:
            flags.append("P")
        if r.random() < 0.12:
            flags.append("I")
        else:
            src = r.choices(["H", "X", "L", ""], [40, 35, 1, 24])[0]
            if src:
                flags.append(src)
        if enc < 0.22:
            flags.append("E")
        elif enc < 0.27:
            flags.append("e")
        port = r.randint(10000, 65000) if r.random() < 0.85 else r.randint(6881, 6889)
        key = ("[%s]:%d" % (ip, port)) if v6 else ("%s:%d" % (ip, port))
        self.peers[h][key] = {
            "ip": ip, "port": port, "client": client, "peer_id_client": pid, "country": self.ipinfo[ip]["country"],
            "country_code": city[2].lower(), "connection": "μTP" if "P" in flags else "BT", "flags": " ".join(flags),
            "flags_desc": "", "progress": 1.0 if seed else round(r.random() * (0.05 if self.torrents[h].get("_dead")
                                                                                  else 0.95), 4), "dl_speed": 0, "up_speed": 0,
            "downloaded": 0, "uploaded": 0, "relevance": round(r.random(), 3), "files": self.torrents[h]["name"],
            "_seed": seed, "_rate": r.lognormvariate(10.8, 1.2), "_pref": r.random(), "_static": flags,
        }
        if watch:
            self.peers[h][key].update(progress=0.0, _watch=True)
        elif r.random() < 0.05:   # spoofs its client name: the peer ID gives it away
            fake_as = r.choice(["qBittorrent 5.0.3", "µTorrent 3.6.0", "Transmission 4.0.6"])
            if fake_as.split()[0] not in client:
                self.peers[h][key]["client"] = fake_as
        elif not seed and not self.torrents[h].get("_dead") and r.random() < 0.05:   # claims to be complete but keeps downloading from you
            self.peers[h][key].update(progress=1.0, _liar=True, _pref=0.9)

    def _step(self):
        t = now()
        dt = max(0.05, min(5.0, t - self.t_last))
        self.t_last = t
        r = self.r
        for h, tor in self.torrents.items():
            peers = self.peers[h]
            st = self.pieces[h]
            complete = all(s == 2 for s in st)
            if h in self.stopped:
                peers.clear()
                tor.update(dlspeed=0, upspeed=0, num_seeds=0, num_leechs=0, eta=8640000,
                           state="stoppedUP" if complete else "stoppedDL")
                continue
            target = 16 if complete else 30
            if r.random() < 0.2 * dt and len(peers) < target + 8:
                self._add_peer(h)
            for k in [k for k, p in peers.items() if p["ip"] in self.banned]:
                peers.pop(k)
            if peers and r.random() < 0.12 * dt and len(peers) > 4:
                k = r.choice(list(peers))
                if not peers[k].get("_watch") or r.random() < 0.1:
                    peers.pop(k)
            tor_prog = tor.get("progress", 0)
            dl_tot = ul_tot = 0
            for p in peers.values():
                active = r.random() < 0.8 and not p.get("_watch")
                dl = 0 if complete or not active or p["progress"] < tor_prog * 0.4 else p["_rate"] * r.uniform(0.5, 1.4)
                ul = 0 if p["_seed"] or not active or p["_pref"] < 0.45 else p["_rate"] * 0.6 * r.uniform(0.4, 1.5)
                if p.get("_liar") and active:
                    ul = max(ul, p["_rate"] * 0.4)
                p["dl_speed"], p["up_speed"] = int(dl), int(ul)
                p["downloaded"] += int(dl * dt)
                p["uploaded"] += int(ul * dt)
                dl_tot += dl
                ul_tot += ul
                if not p["_seed"] and p["progress"] < 1 and not p.get("_watch"):
                    p["progress"] = min(1.0, p["progress"] + (ul + r.uniform(0, 3e5)) * dt / tor["size"])
                fl = list(p["_static"])
                if dl > 0:
                    fl.insert(0, "D")
                elif not complete:
                    fl.insert(0, "d")
                if ul > 0:
                    fl.insert(0, "U")
                elif p["progress"] < 1:
                    fl.insert(0, "u")
                p["flags"] = " ".join(fl)
            tor["dlspeed"], tor["upspeed"] = int(dl_tot), int(ul_tot)
            tor["uploaded"] += int(ul_tot * dt)
            tor["downloaded"] += int(dl_tot * dt)
            self.sess_dl += dl_tot * dt
            self.sess_ul += ul_tot * dt
            self.alltime_ul += ul_tot * dt
            self.alltime_dl += dl_tot * dt
            if not complete and dl_tot > 0:
                got = dl_tot * dt / tor["piece_size"]
                for i in [i for i, s in enumerate(st) if s == 1]:
                    if r.random() < min(0.9, got / 4 + 0.1):
                        st[i] = 2
                missing = [i for i, s in enumerate(st) if s == 0]
                for i in r.sample(missing, min(len(missing), 4)):
                    st[i] = 1
            tor["progress"] = sum(1 for s in st if s == 2) / len(st)
            tor["state"] = "uploading" if tor["progress"] >= 1 else "downloading" if dl_tot > 0 else "stalledDL"
            if tor["state"] == "uploading" and ul_tot == 0:
                tor["state"] = "stalledUP"
            tor["eta"] = int((1 - tor["progress"]) * tor["size"] / dl_tot) if dl_tot > 0 and tor["progress"] < 1 else 8640000
            tor["num_seeds"] = sum(1 for p in peers.values() if p["progress"] >= 1)
            tor["num_leechs"] = len(peers) - tor["num_seeds"]
            tor["availability"] = round(sum(p["progress"] for p in peers.values()), 3)

    def call(self, name, params=None, raw=False):
        params = params or {}
        h = params.get("hash")
        if name == "sync/maindata":
            self._step()
            self.rid += 1
            dl = sum(t.get("dlspeed", 0) for t in self.torrents.values())
            ul = sum(t.get("upspeed", 0) for t in self.torrents.values())
            ss = {"dl_info_speed": int(dl), "up_info_speed": int(ul), "dl_info_data": int(self.sess_dl),
                  "up_info_data": int(self.sess_ul), "alltime_dl": int(self.alltime_dl), "alltime_ul": int(self.alltime_ul),
                  "dht_nodes": 412 + self.r.randint(-6, 6), "connection_status": "connected",
                  "total_peer_connections": sum(len(p) for p in self.peers.values()),
                  "global_ratio": "%.2f" % (self.alltime_ul / max(1, self.alltime_dl)), "total_wasted_session": 1843200,
                  "queueing": True, "read_cache_hits": "71.4", "read_cache_overload": "0", "write_cache_overload": "0",
                  "average_time_queue": self.r.randint(2, 18), "queued_io_jobs": self.r.randint(0, 3),
                  "total_buffers_size": 7340032, "total_queued_size": 0, "free_space_on_disk": 412 * 2 ** 30,
                  "dl_rate_limit": 0, "up_rate_limit": 0, "use_alt_speed_limits": self.alt,
                  "last_external_address_v4": self.own()["query"], "last_external_address_v6": ""}
            return {"rid": self.rid, "full_update": True, "torrents": {k: dict(v) for k, v in self.torrents.items()},
                    "server_state": ss}
        if name == "sync/torrentPeers":
            peers = {k: {kk: vv for kk, vv in p.items() if not kk.startswith("_")} for k, p in self.peers.get(h, {}).items()}
            return {"rid": self.rid, "full_update": True, "peers": peers, "show_flags": True}
        if name == "torrents/pieceStates":
            return list(self.pieces.get(h, []))
        if name == "torrents/properties":
            t = self.torrents.get(h, {})
            st = self.pieces.get(h, [])
            return {"piece_size": t.get("piece_size"), "pieces_num": len(st), "pieces_have": sum(1 for s in st if s == 2),
                    "total_wasted": 262144, "creation_date": int(now() - 86400 * 60), "created_by": "mktorrent 1.1",
                    "comment": "Seed the World demo torrent", "addition_date": t.get("added_on"),
                    "seeding_time": t.get("seeding_time"), "time_elapsed": (t.get("seeding_time") or 0) + 7200,
                    "nb_connections": len(self.peers.get(h, {})), "nb_connections_limit": 100,
                    "peers_total": t.get("num_incomplete"), "seeds_total": t.get("num_complete"),
                    "share_ratio": t.get("ratio"), "reannounce": self.r.randint(10, 1800), "is_private": False}
        if name == "torrents/trackers":
            return [{"url": "** [DHT] **", "status": 2, "num_peers": 210, "msg": ""},
                    {"url": "** [PeX] **", "status": 2, "num_peers": 38, "msg": ""},
                    {"url": "** [LSD] **", "status": 2, "num_peers": 0, "msg": ""},
                    {"url": "udp://tracker.example.org:1337/announce", "status": 2, "num_peers": 50,
                     "num_seeds": 312, "num_leeches": 77, "msg": ""},
                    {"url": "https://torrent.example.net/announce?passkey=SECRET", "status": 4, "num_peers": 0,
                     "msg": "timed out"}]
        if name == "app/version":
            return "v5.0.3 (demo)"
        if name == "app/webapiVersion":
            return "2.11.2"
        if name == "app/networkInterfaceList":
            return [{"name": a["name"], "value": a["guid"]} for a in self.adapters() if a["up"]]
        if name == "app/preferences":
            return {"encryption": 0, "anonymous_mode": False, "upnp": True, "dht": True, "pex": True, "lsd": True,
                    "listen_port": 51413, "current_network_interface": "{demo-0001}", "current_interface_name": "wg-demo",
                    "max_connec": 500, "max_connec_per_torrent": 100, "web_ui_address": "*", "web_ui_port": 8080,
                    "web_ui_upnp": False, "use_https": False, "bypass_local_auth": True,
                    "bypass_auth_subnet_whitelist_enabled": False, "web_ui_csrf_protection_enabled": True,
                    "web_ui_clickjacking_protection_enabled": True, "web_ui_host_header_validation_enabled": True,
                    "ip_filter_enabled": False, "proxy_type": "None", "proxy_peer_connections": False,
                    "random_port": False, "alt_dl_limit": 2048 * 1024, "alt_up_limit": 512 * 1024,
                    "banned_IPs": "\n".join(sorted(self.banned)), **self.prefs_over}
        raise QbError("not found: " + name)

    def stop(self, hashes):
        self.stopped.update(hashes)

    def start(self, hashes):
        for h in hashes:
            if h in self.stopped and h in self.peers:
                for _ in range(self.r.randint(8, 18)):
                    self._add_peer(h)
        self.stopped.difference_update(hashes)

    def ban(self, keys):
        for k in keys:
            self.banned.add(k.rsplit(":", 1)[0].strip("[]"))

    # -- writes used by Plus, simulated
    def set_prefs(self, d):
        self.prefs_over.update(d)

    def ban_ips(self, ips):
        n = len([ip for ip in ips if ip not in self.banned])
        self.banned.update(ips)
        return n

    def unban(self, ips):
        n = len([ip for ip in ips if ip in self.banned])
        self.banned.difference_update(ips)
        return n

    def alt_speed(self, on):
        cur = self.alt
        self.alt = bool(on)
        return cur

    def add_torrent(self, data=None, filename=None, urls=None):
        name = (filename or "").rsplit(".", 1)[0] or (urls or "magnet").split("dn=")[-1].split("&")[0] or "added"
        name = urllib.parse.unquote_plus(name)[:80]
        h = hashlib.sha1(("%s%f" % (name, now())).encode()).hexdigest()
        size = self.r.randint(200, 4000) * MiB
        self.pieces[h] = [0] * max(1, size // (2 * MiB))
        self.torrents[h] = {"name": name, "size": size, "total_size": size, "piece_size": 2 * MiB,
                            "added_on": int(now()), "num_complete": self.r.randint(5, 300),
                            "num_incomplete": self.r.randint(5, 200), "ratio": 0.0, "uploaded": 0, "downloaded": 0,
                            "seeding_time": 0, "category": "demo", "availability": 0, "private": False,
                            "save_path": "D:\\Downloads\\"}
        self.peers[h] = {}
        for _ in range(self.r.randint(6, 12)):
            self._add_peer(h)

    def set_location(self, hashes, path):
        for h in hashes:
            if h in self.torrents:
                self.torrents[h]["save_path"] = path

    def files(self, h):
        t = self.torrents.get(h) or {}
        n = t.get("name") or "file"
        ext = n.rsplit(".", 1)[-1].lower() if "." in n[-6:] else ("mkv" if "4K" in n else "bin")
        return [{"name": n if "." in n[-6:] else n + "." + ext, "size": t.get("size", 0)},
                {"name": "readme.txt", "size": 2048}]

    def trackers_of(self, h):
        t = self.torrents.get(h) or {}
        if t.get("private"):
            return [{"url": "** [DHT] **", "status": 0, "num_peers": 0, "msg": "private torrent"},
                    {"url": "http://tracker.private-demo.example/a1b2c3d4e5f60718293a4b5c6d7e8f90/announce",
                     "status": 2, "num_peers": 40, "num_seeds": 31, "num_leeches": 9, "msg": ""}]
        return self.call("torrents/trackers", {"hash": h})

    def rss_rules(self):
        return dict(self.rss)

    def rss_set_rule(self, name, rule):
        self.rss[name] = rule

    def rss_remove_rule(self, name):
        self.rss.pop(name, None)

    def rss_feeds(self):
        return {name: {"url": url} for name, url in self.feeds.items()}

    def rss_add_feed(self, url):
        self.feeds[urllib.parse.urlsplit(url).hostname or url] = url

    def adapters(self):
        return [{"name": "wg-demo", "desc": "WireGuard Tunnel", "guid": "{demo-0001}", "up": self.vpn_up},
                {"name": "Ethernet", "desc": "Intel(R) Ethernet Connection (17) I219-V", "guid": "{demo-0002}", "up": True},
                {"name": "Wi-Fi", "desc": "Intel(R) Wi-Fi 7 BE200 320MHz", "guid": "{demo-0003}", "up": False}]

    def geo_lookup(self, ips):
        time.sleep(0.4)
        return {ip: {k: v for k, v in self.ipinfo.get(ip, {"status": "fail"}).items() if not k.startswith("_")}
                for ip in ips}

    def own(self):
        if not self.vpn_up:
            return {"status": "success", "query": "198.51.100.23", "country": "Netherlands", "countryCode": "NL",
                    "regionName": "North Holland", "region": "NH", "city": "Amsterdam", "lat": 52.37, "lon": 4.90,
                    "isp": "Example Broadband", "org": "Example Broadband", "as": "AS64496 Example Broadband",
                    "proxy": False,
                    "hosting": False, "mobile": False}
        return {"status": "success", "query": "203.0.113.77", "country": "Germany", "countryCode": "DE",
                "regionName": "Hesse", "region": "HE", "city": "Frankfurt am Main", "lat": 50.11, "lon": 8.68,
                "isp": "M247 Europe SRL", "org": "Example VPN", "as": "AS9009 M247 Europe SRL", "proxy": True,
                "hosting": True, "mobile": False}

    def rdns(self, ip):
        time.sleep(self.r.uniform(0.05, 0.6))
        return self.ipinfo.get(ip, {}).get("_host")

    def ping(self, ip, port, incoming, home):
        info = self.ipinfo.get(ip, {})
        time.sleep(0.1)
        if not info.get("_icmp") or not home:
            return {"rtt": None, "ttl": None, "method": "timeout"}
        d = haversine(home["lat"], home["lon"], info.get("lat", 0), info.get("lon", 0))
        rtt = round(d / 100 * self.r.uniform(1.4, 2.4) + self.r.uniform(4, 22), 1)
        hops = 8 + int(d / 900) + self.r.randint(0, 5)
        return {"rtt": rtt, "ttl": info.get("_ttl0", 64) - hops, "method": "icmp"}


# --------------------------------------------------------------------------- achievements

GiB, TiB, MiB = 2 ** 30, 2 ** 40, 2 ** 20
HOUR, DAY = 3600, 86400
TIER_NAMES = ["Bronze", "Silver", "Gold", "Platinum", "Diamond"]
TIER_ROMAN = ["I", "II", "III", "IV", "V"]


def tier_index(n_goals, i):
    """Tiered achievements go Bronze -> Diamond. One with a single tier is a Bronze: Diamond has to be earned."""
    return i if n_goals <= 5 else i * 5 // n_goals


def tier_label(n_goals, i):
    """Bronze … Diamond; with more than five tiers each metal has steps: Bronze I, Bronze II, …"""
    lv = tier_index(n_goals, i)
    if n_goals <= 5:
        return TIER_NAMES[lv]
    return "%s %s" % (TIER_NAMES[lv], TIER_ROMAN[sum(1 for j in range(i) if tier_index(n_goals, j) == lv)])


TIER_POINTS = [10, 25, 50, 100, 250]
RANKS = [(0, "Script Kiddie"), (100, "Lurker"), (300, "Peer"), (700, "Seeder"), (1500, "Super Seeder"),
         (3000, "Swarm Lord"), (6000, "Netrunner"), (12000, "Legend")]
CONTINENT_FAMS = {"Europe": "eu", "Asia": "as", "Africa": "af", "North America": "na", "South America": "sa",
                  "Oceania": "oc"}

GLOBE_GOALS = [10, 20, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90]
# How hard they are: Bronze takes days, Silver and Gold weeks to months, Platinum about a year and Diamond a year or
# more of steady seeding. Change a goal and raise SCALE: tiers that no longer hold are locked again on the next start.
SCALE = 2
# These count something else since scale 2 (peers instead of kilometres, at once instead of ever), so what was recorded
# for them before says nothing about the new goals.
NEW_MEANING = {"around_clock", "sun_never_sets", "continental", "every_shore", "antipodean", "neighbourhood", "next_door",
               "lag_monster", "speed_of_light", "leak_proof"}

# id, name, category, description ({n} = the tier's goal), metric, unit, goals, mode, how it is measured
FAMILIES = [
    ("first_contact", "First Contact", "Network", "Connect to your first peer", "ips", "count", [1], "max",
     "Unlocks the first time any peer connects."),
    ("heavy_lifter", "Heavy Lifter", "Seeding", "Upload 100 GiB on {n} different torrent(s)", "t100g", "count",
     [1, 10, 50, 100, 250], "max", "Counts torrents in qBittorrent whose all-time upload is at least 100 GiB."),
    ("mega_seed", "Mega Seed", "Seeding", "Upload {n} on a single torrent", "max_tor_ul", "bytes",
     [250 * GiB, TiB, 5 * TiB, 10 * TiB, 25 * TiB], "max", "The biggest all-time upload of any one torrent."),
    ("total_upload", "Pillar Of The Swarm", "Seeding", "Upload {n} in total", "alltime_ul", "bytes",
     [5 * TiB, 25 * TiB, 100 * TiB, 500 * TiB, 1024 * TiB], "max", "qBittorrent's all-time upload counter."),
    ("ratio_master", "Ratio Master", "Seeding", "{n} torrent(s) at ratio 2.0 or higher", "ratio2", "count",
     [5, 25, 100, 250, 500], "max", "Torrents whose share ratio is 2.0+ (uploaded twice their size)."),
    ("benefactor", "Benefactor", "Seeding", "Reach ratio {n} on one torrent", "max_ratio", "ratio",
     [10, 50, 100, 500, 1000], "max", "The highest share ratio of any one torrent."),
    ("marathon", "Marathon", "Seeding", "Seed one torrent for {n}", "max_seed_time", "dur",
     [60 * DAY, 180 * DAY, 365 * DAY, 730 * DAY, 1095 * DAY], "max", "qBittorrent's seeding-time counter."),
    ("librarian", "Librarian", "Seeding", "Keep {n} completed torrents in qBittorrent", "complete_n", "count",
     [50, 250, 500, 1000, 2500], "max", "Completed torrents present at the same time."),
    ("long_haul", "Long Haul", "Seeding", "{n} torrents each seeded for 30+ days", "seed30", "count",
     [10, 50, 100, 250, 500], "max", "Torrents whose seeding time is at least 30 days."),
    ("lifeline", "Lifeline", "Seeding", "Upload to a swarm with 3 or fewer seeds, on {n} torrent(s)", "lifeline",
     "count", [5, 25, 100, 500, 1000], "max", "You're uploading while the tracker reports 3 or fewer seeds in total."),
    ("last_seed", "Last Seed Standing", "Seeding", "Be the only seed while others download, on {n} torrent(s)",
     "last_seed", "count", [1, 10, 25, 100, 250], "max",
     "You're complete and uploading, the swarm has 1 seed (you) and leechers are connected."),
    ("night_shift", "Night Shift", "Seeding", "Upload {n} in one session", "session_ul", "bytes",
     [50 * GiB, 250 * GiB, TiB, 5 * TiB, 10 * TiB], "max", "qBittorrent's upload counter since it last started."),
    ("uplink", "Uplink", "Speed", "Reach {n} total upload speed", "peak_ul", "rate",
     [10 * MiB, 25 * MiB, 50 * MiB, 100 * MiB, 200 * MiB], "max", "Highest total upload speed seen."),
    ("firehose", "Firehose", "Speed", "One peer sends you {n}", "peer_dl", "rate",
     [10 * MiB, 25 * MiB, 50 * MiB, 75 * MiB, 100 * MiB], "max", "Highest download speed from a single peer."),
    ("generous", "Generous", "Speed", "You send one peer {n}", "peer_ul", "rate",
     [5 * MiB, 10 * MiB, 25 * MiB, 50 * MiB, 100 * MiB], "max", "Highest upload speed to a single peer."),
    ("finish_line", "Finish Line", "Downloads", "Finish {n} download(s) while Seed the World watches", "completed",
     "count", [10, 50, 250, 1000, 2500], "max", "Torrents that reach 100% while Seed the World is running."),
    ("big_fish", "Big Fish", "Downloads", "Have a completed torrent of {n} or more", "big_complete", "bytes",
     [50 * GiB, 100 * GiB, 250 * GiB, 500 * GiB, TiB], "max", "Size of your biggest completed torrent."),
    ("cartographer", "Cartographer", "World", "Peers from {n} countries", "regions", "count",
     [100, 150, 185, 210, 225], "max", "Countries you've ever had a peer from (lifetime)."),
    ("continental", "Continental", "World", "{n} peers from every inhabited continent", "ct_each", "count",
     [10, 100, 1000, 10000, 50000], "max", "Unique peers on the continent where you have the fewest. All six have to "
     "get there: Europe, Asia, Africa, North America, South America and Oceania."),
    ("eu", "Grand Tour: Europe", "World", "Peers from {n} European countries", "ct:Europe", "count",
     [30, 40, 45, 48, "all"], "max", "European countries unlocked."),
    ("as", "Silk Road: Asia", "World", "Peers from {n} Asian countries", "ct:Asia", "count",
     [30, 40, 45, 48, "all"], "max", "Asian countries unlocked."),
    ("af", "Safari: Africa", "World", "Peers from {n} African countries", "ct:Africa", "count",
     [20, 35, 45, 50, "all"], "max", "African countries unlocked."),
    ("na", "Frontier: North America", "World", "Peers from {n} North American countries", "ct:North America",
     "count", [12, 20, 28, 34, "all"], "max", "North and Central American and Caribbean countries unlocked."),
    ("sa", "Andes: South America", "World", "Peers from {n} South American countries", "ct:South America", "count",
     [8, 10, 11, 12, "all"], "max", "South American countries unlocked."),
    ("oc", "Island Hopper: Oceania", "World", "Peers from {n} countries in Oceania", "ct:Oceania", "count",
     [5, 10, 15, 20, "all"], "max", "Oceania countries unlocked."),
    ("world_at_once", "World At Once", "World", "{n} countries connected at the same time", "cc_at_once", "count",
     [25, 50, 75, 100, 150], "max", "Most countries in your live peer list at one moment."),
    ("seed_the_world", "Seed The World", "World", "Share with {n} of the globe at the same moment", "globe_pct", "pct",
     GLOBE_GOALS, "max", "Land area of every country you uploaded to or downloaded from in the last minute, "
     "as a share of all the land on Earth (Antarctica doesn't count). Idle connections don't count."),
    ("every_shore", "Every Shore", "World", "Keep sharing with all 6 inhabited continents for {n} without a break",
     "shore_hold", "dur", [HOUR, 6 * HOUR, DAY, 7 * DAY, 30 * DAY], "max",
     "The clock runs while you upload to or download from all six within a minute, and resets when one drops out."),
    ("hold_the_globe", "Hold The Globe", "World", "Keep sharing with 25% of the globe for {n} without a break",
     "globe_hold", "dur", [6 * HOUR, DAY, 3 * DAY, 7 * DAY, 30 * DAY], "max",
     "The clock starts at 25% of the globe and resets when you drop below it."),
    ("sun_never_sets", "The Sun Never Sets", "World", "Share across {n} of the world's 24 time zones at the same moment",
     "tz_at_once", "count", [8, 12, 16, 20, 24], "max", "One-hour time zones you uploaded to or downloaded from within "
     "one minute. Places on a half hour count towards the next full hour."),
    ("sightseer", "Sightseer", "World", "See {n} place(s) you've shared with in Street View", "sights", "count",
     [10, 50, 100, 500, 1000], "max", "Open Street View from a connection, a passport stamp or the place of the day. "
     "Each city counts once."),
    ("daily_traveller", "Daily Traveller", "World", "Visit the place of the day {n} days in a row", "pod_streak", "count",
     [7, 30, 100, 200, 365], "max", "A new place you've shared with is picked every day. Go and see it before midnight."),
    ("antipodean", "Antipodean", "World", "{n} peers more than 15,000 km away", "far", "count",
     [10, 100, 1000, 10000, 100000], "max", "Unique peers at least 15,000 km from your location (great-circle distance)."),
    ("neighbourhood", "Neighbourhood Watch", "World", "{n} peers within 100 km of you", "near", "count",
     [10, 100, 1000, 5000, 25000], "max", "Unique peers in a known city at most 100 km from your location."),
    ("city_collector", "City Collector", "World", "Peers from {n} different cities", "cities", "count",
     [1000, 2500, 5000, 10000, 25000], "max", "Distinct city + country pairs."),
    ("hometown", "Hometown Hero", "World", "{n} peer(s) in your own city", "hometown", "count",
     [10, 100, 500, 2500, 10000], "max", "Peers whose city matches your --home city."),
    ("around_clock", "Around The Clock", "World", "Be connected to {n} of the world's 24 time zones at the same moment",
     "tz_live", "count", [12, 16, 20, 22, 24], "max", "One-hour time zones in your live peer list at one moment. Diamond "
     "is every time zone on Earth at once. Places on a half hour count towards the next full hour."),
    ("night_owl", "Night Owl", "World", "{n} peers connected at 2–5 a.m. their time", "night", "count",
     [100, 1000, 10000, 100000, 1000000], "max", "Peers whose local time was between 02:00 and 05:00 when they connected."),
    ("hive_mind", "Hive Mind", "Network", "{n} unique peers", "ips", "count",
     [1000, 10000, 100000, 1000000, 5000000], "max", "Distinct IP addresses (stored only as hashes)."),
    ("crowd_surfer", "Crowd Surfer", "Network", "{n} peers connected at once", "concurrent", "count",
     [250, 500, 1000, 2000, 5000], "max", "Most peers connected at one moment, across all torrents. From 500 on you need "
     "a higher connection limit in qBittorrent."),
    ("asn_collector", "ASN Collector", "Network", "Peers from {n} different networks", "asns", "count",
     [1000, 2500, 5000, 10000, 20000], "max", "Distinct autonomous systems (ISPs and hosting networks)."),
    ("polyglot", "Polyglot", "Network", "{n} different client programs", "clients", "count",
     [20, 35, 50, 75, 100], "max", "Distinct client names, ignoring version."),
    ("version_hoarder", "Version Hoarder", "Network", "{n} different client versions", "versions", "count",
     [100, 250, 500, 1000, 2500], "max", "Distinct client name + version strings."),
    ("exotic", "Exotic Client", "Network", "{n} uncommon client programs", "exotic", "count",
     [10, 20, 35, 50, 75], "max", "Clients other than qBittorrent, µTorrent, libtorrent, Transmission, BitTorrent, Deluge."),
    ("seedbox_hunter", "Seedbox Hunter", "Network", "{n} peers running in datacenters", "dc", "count",
     [10, 100, 1000, 10000, 100000], "max", "Peers on hosting / datacenter networks."),
    ("masked", "Masked Strangers", "Network", "{n} peers behind a VPN or proxy", "vpn", "count",
     [100, 1000, 10000, 100000, 1000000], "max", "Peers whose address belongs to a VPN or proxy provider."),
    ("on_the_go", "On The Go", "Network", "{n} peers on mobile networks", "mob", "count",
     [50, 500, 5000, 50000, 500000], "max", "Peers on cellular carrier networks."),
    ("next_gen", "Next Generation", "Network", "{n} peers over IPv6", "v6", "count",
     [50, 500, 5000, 50000, 500000], "max", "Peers connected over IPv6."),
    ("open_door", "Open Door", "Network", "{n} peers connected to you", "inc", "count",
     [25, 250, 2500, 25000, 250000], "max", "Inbound connections (needs a reachable listening port)."),
    ("dht_hunter", "Hash Table Hunter", "Network", "{n} peers found through DHT", "dht", "count",
     [100, 1000, 10000, 100000, 1000000], "max", "Peers discovered via the distributed hash table."),
    ("word_of_mouth", "Word Of Mouth", "Network", "{n} peers found through peer exchange", "pex", "count",
     [100, 1000, 10000, 100000, 1000000], "max", "Peers other peers told you about (PeX)."),
    ("lan_party", "LAN Party", "Network", "{n} peer(s) found on your local network", "lan", "count",
     [1, 5, 10, 25, 50], "max", "Peers found by Local Service Discovery."),
    ("old_friends", "Old Friends", "Network", "Keep one connection open for {n}", "conn_dur", "dur",
     [6 * HOUR, DAY, 3 * DAY, 7 * DAY, 30 * DAY], "max", "Longest single peer connection seen by Seed the World."),
    ("cipher", "Cipher", "Security", "{n} encrypted peers", "enc", "count", [100, 1000, 10000, 100000, 1000000], "max",
     "Distinct peers using RC4 or an encrypted handshake."),
    ("dark_channel", "Dark Channel", "Security", "{n} encrypted peers at the same time", "enc_at_once", "count",
     [50, 100, 250, 500, 1000], "max", "Most encrypted peers connected at one moment."),
    ("tin_foil", "Tin Foil Hat", "Security", "100% encrypted with {n}+ peers connected", "tinfoil", "count",
     [50, 100, 200, 350, 500], "max", "Every connected peer encrypted, with at least this many peers."),
    ("ghost", "Ghost Protocol", "Security", "{n} behind a VPN with Seed the World running", "vpn_time", "dur",
     [DAY, 7 * DAY, 30 * DAY, 180 * DAY, 365 * DAY], "max", "Time your public IP looked like a VPN/proxy."),
    ("guardian", "Guardian", "Security", "Kill switch armed for {n}", "ks_time", "dur",
     [DAY, 7 * DAY, 30 * DAY, 180 * DAY, 365 * DAY], "max", "Time the kill switch has been armed."),
    ("next_door", "Next Door", "Physics", "Ping {n} peers in under 20 ms", "ping_fast", "count",
     [10, 100, 1000, 5000, 25000], "max", "Unique peers that answered a ping in less than 20 ms."),
    ("lag_monster", "Lag Monster", "Physics", "Ping {n} peers at 500 ms or more", "ping_slow", "count",
     [10, 100, 1000, 10000, 50000], "max", "Unique peers that took half a second or longer to answer a ping."),
    ("speed_of_light", "Speed Of Light", "Physics", "{n} pings at half the speed of light or better (500+ km away)",
     "ping_light", "count", [10, 100, 1000, 10000, 50000], "max",
     "Light in fibre covers ~200 km per ms. Unique peers whose ping came within 50% of that limit. Pings faster than "
     "light don't count: that address isn't where the map says it is."),
    ("watchtower", "Watchtower", "Physics", "Run Seed the World for {n} in total", "run_time", "dur",
     [DAY, 7 * DAY, 30 * DAY, 180 * DAY, 365 * DAY], "max", "Total time the Seed the World engine has been running."),
    ("exterminator", "Exterminator", "Security", "Ban {n} threats", "bans_total", "count",
     [50, 500, 5000, 25000, 100000], "max", "Peers banned by you, your rules or a blocklist."),
    ("challenger", "Challenger", "Seeding", "Complete {n} weekly challenges", "challenges", "count",
     [5, 25, 75, 150, 300], "max", "Three new challenges every Monday, on the Achievements tab."),
    # hidden until unlocked
    ("ghostbuster", "Ghostbuster", "Security", "Ban {n} watcher(s)", "bans_watch", "count", [1, 10, 100, 1000, 5000], "max",
     "Ban peers that behave like monitoring nodes.", True),
    ("red_handed", "Caught Red-Handed", "Security", "Ban {n} peer(s) that faked their client or progress", "fakes",
     "count", [1, 50, 500, 5000, 25000], "max", "Peer Guard spotted the lie.", True),
    ("leak_proof", "Leak Proof", "Security", "Pass every step of the leak test on {n} different day(s)", "leak_days",
     "count", [1, 7, 30, 100, 365], "max", "Run the leak test on the Security tab with nothing failing. Each day counts once.",
     True),
    ("lawmaker", "Lawmaker", "Security", "Have {n} Peer Guard rules switched on", "rules_on", "count", [3], "max",
     "Rules on the Guard tab.", True),
]
FAM_BY_ID = {f[0]: f for f in FAMILIES}
SET_METRICS = {"cities", "clients", "versions", "exotic", "lifeline", "last_seed", "completed", "asns", "sights", "leak_days"}
# What's remembered about each unique peer, one bit each (PeerBook). Only ever add to the end.
PEER_FLAGS = ["dc", "vpn", "mob", "v6", "enc", "inc", "dht", "pex", "lan", "night", "hometown", "far", "near", "ping_fast",
              "ping_slow", "ping_light", "ct_eu", "ct_as", "ct_af", "ct_na", "ct_sa", "ct_oc"]
PEER_BIT = {n: 1 << i for i, n in enumerate(PEER_FLAGS)}
FAR_KM, NEAR_KM, FAST_MS, SLOW_MS = 15000, 100, 20, 500
COMMON_CLIENTS = ("qbittorrent", "µtorrent", "μtorrent", "utorrent", "libtorrent", "transmission", "bittorrent", "deluge")


def fmt_bytes(b):
    for u in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(b) < 1024 or u == "PiB":
            return ("%d %s" % (b, u)) if u == "B" or abs(b) >= 100 else ("%.3g %s" % (b, u))
        b /= 1024.0


def fmt_goal(v, unit):
    if unit == "bytes":
        return fmt_bytes(v)
    if unit == "rate":
        return fmt_bytes(v) + "/s"
    if unit == "dur":
        if v >= 365 * DAY and v % (365 * DAY) == 0:
            return "%d year%s" % (v // (365 * DAY), "" if v == 365 * DAY else "s")
        if v == DAY:
            return "1 day"
        if v >= DAY:
            return ("%.1f" % (v / DAY)).rstrip("0").rstrip(".") + " days"
        if v >= HOUR:
            return ("%.1f" % (v / HOUR)).rstrip("0").rstrip(".") + " h"
        return fmt_dur(v)
    if unit == "km":
        return "{:,} km".format(int(v))
    if unit == "ms":
        return "%g ms" % round(v, 1)
    if unit == "pct":
        return "%g%%" % v
    if unit == "ratio":
        return "%g" % v
    return "{:,}".format(int(v))


def tier_desc(f, goal):
    t = f[3].replace("{n}", fmt_goal(goal, f[5]))
    if goal == 1:
        return t.replace(" different", "").replace("(s)", "")
    return t.replace("(s)", "s")


def family_goals(f):
    goals = f[6]
    if f[4].startswith("ct:"):
        total = sum(1 for c in COUNTRIES.values() if c.get("ct") == f[4][3:])
        out = []
        for g in goals:
            g = total if g == "all" else min(g, total)
            if not out or g > out[-1]:
                out.append(g)
        return out
    return goals


def tz_hour(off):
    """A UTC offset in seconds as one of the 24 one-hour zones around the globe, -11 to +12. Half hours count towards the
    next full one (India's +5:30 is 6), and +13 and +14 are the same hour of the day as -11 and -10."""
    h = math.floor(off / 3600 + 0.5)
    return h - 24 if h > 12 else h + 24 if h < -11 else h


class PeerBook:
    """Every unique peer you've met: a hash of its address and one bit per thing known about it (PEER_FLAGS).

    It's a small database file instead of JSON because the biggest goals are in the millions: a million peers take
    about 15 MB on disk and almost nothing in memory. New ones wait in `new` until flush() writes them in one go."""

    def __init__(self, path):
        self.path, self.new = path, {}
        try:
            self._open()
        except sqlite3.DatabaseError:      # damaged file: keep it for a look, and start again
            try:
                self.db.close()
            except Exception:
                pass
            os.replace(path, "%s.damaged-%s" % (path, time.strftime("%Y%m%d-%H%M%S")))
            self._open()

    def _open(self):
        self.db = sqlite3.connect(self.path or ":memory:", check_same_thread=False, timeout=5, isolation_level=None)
        self.db.execute("CREATE TABLE IF NOT EXISTS peers(h INTEGER PRIMARY KEY, m INTEGER NOT NULL)")
        self.total, self.n = 0, dict.fromkeys(PEER_FLAGS, 0)
        for m, c in self.db.execute("SELECT m, COUNT(*) FROM peers GROUP BY m"):
            self.total += c
            self._count(m, c)

    def _count(self, m, c=1):
        for name, bit in PEER_BIT.items():
            if m & bit:
                self.n[name] += c

    def mask(self, h):
        """What's known about this peer, or None if it's new."""
        if h in self.new:
            return self.new[h]
        r = self.db.execute("SELECT m FROM peers WHERE h=?", (h,)).fetchone()
        return r[0] if r else None

    def add(self, h, bits=0):
        """Remember a peer. Returns the bits that are new for it, or None if nothing changed."""
        old = self.mask(h)
        gained = bits & ~(old or 0)
        if old is not None and not gained:
            return None
        self.new[h] = (old or 0) | bits
        if old is None:
            self.total += 1
        self._count(gained)
        return gained

    def flush(self):
        if not self.new:
            return
        rows = list(self.new.items())
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.executemany("INSERT INTO peers(h, m) VALUES(?, ?) ON CONFLICT(h) DO UPDATE SET m=excluded.m", rows)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        self.new = {}


def peer_key(ip):
    return int(ip_hash(ip), 16)


class Achievements:
    def __init__(self, path):
        self.path = path
        d = load_json(path, {}, keep=True) if path else {}
        ver = d.get("v")
        self.unlocked = (d.get("unlocked") or {}) if ver in (2, 3) else {}
        self.regions = d.get("regions") or {}
        self.continents = d.get("continents") or {}
        sets = d.get("sets") or {}
        if d and ver not in (2, 3):  # migrate the v1 file
            sets = {"clients": d.get("clients", []), "asns": d.get("asns", []), "ips": d.get("ips", [])}
        self.vals = d.get("vals") or {}
        self.unlocked = {k: v for k, v in self.unlocked.items() if not k.startswith("time_traveller:")}
        self.cause = d.get("cause") or {}
        self.since = d.get("since") or now()
        self.last_tick = None
        self.dirty = True
        self.lock = threading.RLock()
        if d and ver != 3 and path:
            bak = path + ".before-3.0-goals.bak"
            if not os.path.exists(bak):
                shutil.copy2(path, bak)
        self.book = PeerBook(os.path.join(os.path.dirname(path), "peers.db") if path else None)
        if ver != 3:   # peers used to be lists of hashes in this file, one list per kind
            for name in ["ips"] + PEER_FLAGS:
                for hh in sets.pop(name, ()):
                    self.book.add(int(hh, 16), PEER_BIT.get(name, 0))
            sets.pop("tz", None)
            if self.vals.get("leak_pass"):
                sets["leak_days"] = ["earlier"]
        for old in ("replays", "dist_max", "near_min", "ping_min", "ping_max", "eff_max", "leak_pass", "ct_at_once"):
            self.vals.pop(old, None)
        if d and d.get("scale") != SCALE:
            self.vals.pop("tz_at_once", None)      # counted half-hour zones separately before
        self.sets = {k: set(v) for k, v in sets.items()}
        self.need_geo = bool(d) and (ver != 3 or bool(d.get("need_geo")))
        self.relocked = 0
        if d and d.get("scale") != SCALE:
            self._rescale()

    def _rescale(self):
        """The goals changed: lock every tier you wouldn't have under the new ones. What you've counted so far stays, and
        tiers you still deserve keep their date and connection."""
        before, keep = len(self.unlocked), {}
        for f in FAMILIES:
            v = self.value(f[4])
            for i, goal in enumerate(family_goals(f)):
                key = "%s:%d" % (f[0], i + 1)
                if v is None or not (v <= goal if f[7] == "min" else v >= goal):
                    break
                recs = [r for k, r in self.unlocked.items() if k.rsplit(":", 1)[0] == f[0] and f[0] not in NEW_MEANING]
                fits = [r for r in recs if r.get("value") is not None and
                        (r["value"] <= goal if f[7] == "min" else r["value"] >= goal)]
                if fits and self.unlocked.get(key) in fits:
                    keep[key] = self.unlocked[key]
                elif fits:
                    keep[key] = min(fits, key=lambda r: r["t"])
                else:
                    c = self.cause.get(f[4]) or [None, None]
                    keep[key] = {"t": now(), "value": v, "conn": c[0], "torrent": c[1]}
        self.unlocked = keep
        self.relocked = max(0, before - len(keep))
        self.dirty = True

    def fill_geo(self, geos, home):
        """Once, after the move to PeerBook: work out distance and continent for the peers you'd already met, from the
        saved locations. Doesn't announce anything."""
        with self.lock:
            self.need_geo = False
            for ip, g in geos.items():
                h = peer_key(ip)
                if g.get("status") == "success" and self.book.mask(h) is not None:
                    dist = haversine(home["lat"], home["lon"], g["lat"], g["lon"]) if g.get("lat") is not None else None
                    self.book.add(h, self._place_bits(g.get("countryCode"), dist, g.get("city")))
            self._check([])
            self.dirty = True

    @staticmethod
    def _place_bits(cc, dist, city):
        fam = CONTINENT_FAMS.get(COUNTRIES.get(cc, {}).get("ct"))
        bits = PEER_BIT["ct_" + fam] if fam else 0
        if dist is not None:
            bits |= PEER_BIT["far"] if dist >= FAR_KM else 0
            bits |= PEER_BIT["near"] if city and dist <= NEAR_KM else 0
        return bits

    def save(self):
        if not self.path or not self.dirty:
            return
        with self.lock:
            self.book.flush()
            obj = {"v": 3, "scale": SCALE, "unlocked": self.unlocked, "regions": self.regions, "continents": self.continents,
                   "sets": {k: sorted(v, key=str) for k, v in self.sets.items()}, "vals": self.vals,
                   "cause": self.cause, "since": self.since, "need_geo": self.need_geo}
            save_json(self.path, obj)      # inside the lock: a tick can't change these while they're being written
            self.dirty = False

    # -- metric plumbing
    def _add(self, name, item, conn=None, torrent=None):
        s = self.sets.setdefault(name, set())
        if item not in s:
            s.add(item)
            self.cause[name] = [conn, torrent]
            self.dirty = True

    def _flag(self, ip, bits, conn=None, torrent=None):
        """Remember a peer and what it is (PEER_FLAGS)."""
        gained = self.book.add(peer_key(ip), bits)
        if gained is None:
            return
        self.dirty = True
        for name, bit in PEER_BIT.items():
            if gained & bit:
                self.cause["ct_each" if name.startswith("ct_") else name] = [conn, torrent]

    def _bump(self, name, v, conn=None, torrent=None):
        if v is None:
            return
        cur = self.vals.get(name)
        if cur is None or v > cur:
            self.vals[name] = v
            self.cause[name] = [conn, torrent]
            self.dirty = True

    def value(self, metric):
        if metric in SET_METRICS:
            return len(self.sets.get(metric, ()))
        if metric == "ips":
            return self.book.total
        if metric in PEER_BIT:
            return self.book.n[metric]
        if metric == "ct_each":
            return min(self.book.n["ct_" + x] for x in CONTINENT_FAMS.values())
        if metric == "regions":
            return len(self.regions)
        if metric == "continents":
            return len(self.continents)
        if metric.startswith("ct:"):
            return sum(1 for cc in self.regions if COUNTRIES.get(cc, {}).get("ct") == metric[3:])
        return self.vals.get(metric)

    def _check(self, out):
        for f in FAMILIES:
            v = self.value(f[4])
            if v is None:
                continue
            for i, goal in enumerate(family_goals(f)):
                key = "%s:%d" % (f[0], i + 1)
                if key in self.unlocked:
                    continue
                if not (v <= goal if f[7] == "min" else v >= goal):
                    break
                c = self.cause.get(f[4]) or [None, None]
                self.unlocked[key] = {"t": now(), "value": v, "conn": c[0], "torrent": c[1]}
                self.dirty = True
                tiers = len(family_goals(f))
                out.append({"k": "ach", "id": f[0], "tier": i + 1, "tiers": tiers, "name": f[1], "cat": f[2],
                            "tier_name": tier_label(tiers, i), "level": tier_index(tiers, i),
                            "roman": TIER_ROMAN[tier_index(tiers, i)],
                            "desc": tier_desc(f, goal), "conn": c[0], "torrent": c[1]})

    def note_ip(self, ip):
        with self.lock:
            self._flag(ip, 0)

    # -- inputs
    def on_connection(self, pv, conn, torrent, home):
        out = []
        with self.lock:
            bits = 0
            self.cause["ips"] = [conn, torrent]
            cc = pv.get("cc")
            if cc and cc not in self.regions and cc in COUNTRIES:
                self.regions[cc] = {"t": now(), "conn": conn, "torrent": torrent, "n": len(self.regions) + 1}
                self.cause["regions"] = [conn, torrent]
                ct = COUNTRIES[cc].get("ct")
                self.cause["ct:%s" % ct] = [conn, torrent]
                self.dirty = True
                out.append({"k": "region", "cc": cc, "name": COUNTRIES[cc]["n"], "n": len(self.regions), "conn": conn})
                if ct and ct not in self.continents and ct in CONTINENT_FAMS:
                    self.continents[ct] = {"t": now(), "conn": conn}
                    self.cause["continents"] = [conn, torrent]
            if pv.get("geo_ok"):
                if pv.get("city"):
                    self._add("cities", "%s|%s" % (pv["city"], cc), conn, torrent)
                    if home and home.get("city") and pv["city"].lower() == home["city"].lower():
                        bits |= PEER_BIT["hometown"]
                bits |= self._place_bits(None, pv.get("dist"), pv.get("city"))
            bits |= self._place_bits(cc, None, None)
            off = pv.get("tzo")
            if off is not None:
                utc = datetime.now(timezone.utc)
                if 2 <= (utc.hour + utc.minute / 60 + off / 3600) % 24 < 5:
                    bits |= PEER_BIT["night"]
            cl = (pv.get("cl") or "").strip()
            if cl:
                base = cl.split(" ")[0].split("/")[0]
                self._add("clients", base, conn, torrent)
                self._add("versions", cl, conn, torrent)
                if not any(c in cl.lower() for c in COMMON_CLIENTS) and "unknown" not in cl.lower():
                    self._add("exotic", base, conn, torrent)
            asn = (pv.get("asn") or "").split(" ")[0]
            if asn.startswith("AS"):
                self._add("asns", asn, conn, torrent)
            fl = pv.get("fl", "")
            for name, ok in (("dc", pv.get("dc")), ("vpn", pv.get("prx")), ("mob", pv.get("mob")),
                             ("v6", ":" in (pv.get("ip") or "")), ("enc", pv.get("enc")), ("inc", "I" in fl),
                             ("dht", "H" in fl), ("pex", "X" in fl), ("lan", "L" in fl)):
                if ok:
                    bits |= PEER_BIT[name]
            if pv.get("ip"):
                self._flag(pv["ip"], bits, conn, torrent)
            self._check(out)
        return out

    def on_ping(self, rtt, dist, conn, torrent):
        out = []
        if rtt is None:
            return out
        with self.lock:
            bits = PEER_BIT["ping_fast"] if rtt < FAST_MS else PEER_BIT["ping_slow"] if rtt >= SLOW_MS else 0
            if dist and dist > 500 and 50 <= dist / 100 / max(rtt, 0.01) * 100 <= 100:
                bits |= PEER_BIT["ping_light"]
            if bits and conn.get("ip"):
                self._flag(conn["ip"], bits, conn, torrent)
            self._check(out)
        return out

    def on_tick(self, eng, peers):
        out = []
        t = now()
        with self.lock:
            dt = 0 if self.last_tick is None else max(0, min(30, t - self.last_tick))
            self.last_tick = t
            v = self.vals
            v["run_time"] = v.get("run_time", 0) + dt
            if eng.shield_since:
                v["vpn_time"] = v.get("vpn_time", 0) + dt
            if eng.ks.armed:
                v["ks_time"] = v.get("ks_time", 0) + dt
            ss = eng.server
            tors = list(eng.torrents.values())
            big = [x for x in tors if (x.get("uploaded") or 0) >= 100 * GiB]
            self._bump("t100g", len(big), None, big[-1].get("name") if big else None)
            top = max(tors, key=lambda x: x.get("uploaded") or 0, default=None)
            if top:
                self._bump("max_tor_ul", top.get("uploaded") or 0, None, top.get("name"))
            self._bump("alltime_ul", ss.get("alltime_ul"))
            self._bump("session_ul", ss.get("up_info_data"))
            self._bump("peak_ul", ss.get("up_info_speed"))
            r2 = [x for x in tors if (x.get("ratio") or 0) >= 2]
            self._bump("ratio2", len(r2), None, r2[-1].get("name") if r2 else None)
            topr = max(tors, key=lambda x: x.get("ratio") or 0, default=None)
            if topr:
                self._bump("max_ratio", round(topr.get("ratio") or 0, 2), None, topr.get("name"))
            tops = max(tors, key=lambda x: x.get("seeding_time") or 0, default=None)
            if tops:
                self._bump("max_seed_time", tops.get("seeding_time") or 0, None, tops.get("name"))
            done = [x for x in tors if (x.get("progress") or 0) >= 1]
            self._bump("complete_n", len(done))
            self._bump("seed30", sum(1 for x in tors if (x.get("seeding_time") or 0) >= 30 * DAY))
            for x in done:
                sz = x.get("size") or x.get("total_size") or 0
                self._bump("big_complete", sz, None, x.get("name"))
                swarm_seeds = x.get("num_complete")
                if (x.get("upspeed") or 0) > 0 and swarm_seeds is not None and 0 < swarm_seeds <= 3:
                    self._add("lifeline", x.get("hash"), None, x.get("name"))
                if (x.get("upspeed") or 0) > 0 and swarm_seeds == 1 and (x.get("num_leechs") or 0) > 0:
                    self._add("last_seed", x.get("hash"), None, x.get("name"))
            n = len(peers)
            self._bump("concurrent", n)
            self._bump("cc_at_once", len({p["cc"] for p in peers if p["cc"]}))
            gl = eng.globe_view()
            self._bump("globe_pct", gl["pct"] or None)
            self._bump("shore_hold", round(gl["shore"]) or None)
            self._bump("tz_at_once", gl["tz"] or None)
            self._bump("tz_live", len({tz_hour(p["tzo"]) for p in peers if p["tzo"] is not None}) or None)
            self._bump("globe_hold", round(gl["hold"]) or None)
            enc = sum(1 for p in peers if p["enc"])
            self._bump("enc_at_once", enc)
            if n >= 10 and enc == n:
                self._bump("tinfoil", n)
            for p in peers:
                if p["dl"] > (v.get("peer_dl") or 0):
                    self._bump("peer_dl", p["dl"], eng.conn_record(p), eng.torrent_name(p["h"]))
                if p["ul"] > (v.get("peer_ul") or 0):
                    self._bump("peer_ul", p["ul"], eng.conn_record(p), eng.torrent_name(p["h"]))
                if p["age"] > (v.get("conn_dur") or 0):
                    self._bump("conn_dur", p["age"], eng.conn_record(p), eng.torrent_name(p["h"]))
            self._check(out)
        return out

    def finish(self, name, h):
        out = []
        with self.lock:
            self._add("completed", h, None, name)
            self._check(out)
        return out

    def on_sight(self, city, cc, streak):
        """You went to look at a place in Street View."""
        out = []
        with self.lock:
            if city and cc:
                self._add("sights", "%s|%s" % (city, cc))
            self._bump("pod_streak", streak or None)
            self._check(out)
        return out

    def points(self):
        pts = int(self.vals.get("chal_pts", 0))
        for key in self.unlocked:
            fid, tier = key.rsplit(":", 1)
            f = FAM_BY_ID.get(fid)
            if f:
                pts += TIER_POINTS[tier_index(len(family_goals(f)), int(tier) - 1)]
        return pts

    def rank(self):
        pts = self.points()
        cur, nxt = RANKS[0], None
        for i, r in enumerate(RANKS):
            if pts >= r[0]:
                cur = r
                nxt = RANKS[i + 1] if i + 1 < len(RANKS) else None
        return {"points": pts, "name": cur[1], "floor": cur[0], "next": nxt[1] if nxt else None,
                "next_at": nxt[0] if nxt else None, "level": RANKS.index(cur) + 1}

    def summary(self):
        with self.lock:
            total = sum(len(family_goals(f)) for f in FAMILIES)
            return {"unlocked": len(self.unlocked), "total": total, "regions": len(self.regions),
                    "regions_total": len(COUNTRIES), "continents": len(self.continents),
                    "unique": self.book.total, "cc": sorted(self.regions), "rank": self.rank(),
                    "land": land_pct(self.regions)}

    def full(self):
        with self.lock:
            fams = []
            for f in FAMILIES:
                goals = family_goals(f)
                v = self.value(f[4])
                tiers = []
                for i, g in enumerate(goals):
                    tiers.append({"tier": i + 1, "goal": g, "goal_s": fmt_goal(g, f[5]),
                                  "desc": tier_desc(f, g),
                                  "name": tier_label(len(goals), i), "level": tier_index(len(goals), i),
                                  "roman": TIER_ROMAN[tier_index(len(goals), i)],
                                  "points": TIER_POINTS[tier_index(len(goals), i)],
                                  "rec": self.unlocked.get("%s:%d" % (f[0], i + 1))})
                got = sum(1 for x in tiers if x["rec"])
                nxt = tiers[got] if got < len(tiers) else None
                pct = None
                if nxt and v is not None:
                    if f[7] == "min":
                        pct = min(1.0, nxt["goal"] / v) if v else 1.0
                    else:
                        pct = min(1.0, v / nxt["goal"]) if nxt["goal"] else 1.0
                fam = {"id": f[0], "name": f[1], "cat": f[2], "unit": f[5], "mode": f[7], "how": f[8],
                       "value": v, "value_s": fmt_goal(v, f[5]) if v is not None else None,
                       "tiers": tiers, "got": got, "next": nxt, "pct": pct, "hidden": len(f) > 9 and f[9]}
                if fam["hidden"] and not got:
                    fam.update(name="???", how="Hidden achievement: keep exploring.", value_s=None, pct=None)
                    for x in tiers:
                        x["desc"] = "Hidden achievement"
                    fam["next"] = dict(nxt, desc="Hidden achievement", goal_s="?") if nxt else None
                fams.append(fam)
            regions = sorted((dict(r, cc=cc, name=COUNTRIES.get(cc, {}).get("n", cc), ct=COUNTRIES.get(cc, {}).get("ct"))
                              for cc, r in self.regions.items()), key=lambda x: x["n"])
            return {"families": fams, "regions": regions, "summary": self.summary(), "since": self.since,
                    "ranks": RANKS, "tier_names": TIER_NAMES, "tier_points": TIER_POINTS}


# --------------------------------------------------------------------------- console log (the CMD window)

def enable_vt():
    if sys.platform != "win32":
        return
    try:
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-11)
        m = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(m)):
            k.SetConsoleMode(h, m.value | 0x0004)
        k.SetConsoleTitleW("SEED THE WORLD // live wire")
    except Exception:
        pass


def _c(n):
    return "\x1b[38;5;%dm" % n


RST, BOLD = "\x1b[0m", "\x1b[1m"
GRN, BLU, WHT, DIM, PNK, YEL, ORG, PUR, CYN, DRK = (_c(48), _c(75), _c(255), _c(245), _c(197), _c(220), _c(208),
                                                    _c(141), _c(51), _c(239))
SOF, SOF2 = _c(250), _c(244)


def _lat(ms):
    return GRN if ms < 60 else YEL if ms < 140 else ORG if ms < 250 else PNK


def fmt_dur(s):
    s = int(max(0, s))
    if s < 60:
        return "%ds" % s
    if s < 3600:
        return "%dm %02ds" % (s // 60, s % 60)
    if s < 86400:
        return "%dh %02dm" % (s // 3600, s % 3600 // 60)
    return "%dd %dh" % (s // 86400, s % 86400 // 3600)


def fmt_event(e):
    t = SOF2 + time.strftime("%H:%M:%S", time.localtime(e["t"])) + RST + " "
    k = e["k"]
    loc = lambda city, cc: (city + ", " if city else "") + (cc or "??")
    if k == "conn":
        return "%s%s[+]%s %s%s:%s%s %s%s%s" % (t, GRN + BOLD, RST, BLU, e.get("ip"), e.get("port"), RST,
                                             WHT, loc(e.get("city"), e.get("cc")), RST)
    if k == "disc":
        return "%s%s[-]%s %s%s%s closed" % (t, PNK + BOLD, RST, BLU, e.get("ip"), RST)
    if k == "ping":
        rtt = e.get("rtt")
        tm = (PNK + "timeout" + RST) if rtt is None else (_lat(rtt) + "%.1f ms" % rtt + RST)
        return "%s%sping%s %s%s%s %s" % (t, PUR, RST, BLU, e.get("ip"), RST, tm)
    if k == "rdns":
        return "%s%srdns%s %s%s%s → %s%s%s" % (t, CYN, RST, BLU, e.get("ip"), RST, WHT, e.get("host"), RST)
    if k == "region":
        return "%s%sregion unlocked » %s #%s%s" % (t, YEL + BOLD, e.get("name"), e.get("n"), RST)
    if k == "chal":
        return "%s%s◆ weekly challenge complete » %s · +%s pts%s" % (t, YEL + BOLD, e.get("name"), e.get("pts"), RST)
    if k == "ach":
        return "%s%s★ achievement unlocked » %s · %s%s %s— %s%s" % (t, YEL + BOLD, e.get("name"), e.get("tier_name"),
                                                                RST, SOF, e.get("desc"), RST)
    if k == "torrent":
        return "%s%storrent%s %s%s%s %s%s%s" % (t, CYN, RST, WHT, e.get("name"), RST, GRN, e.get("msg"), RST)
    if k == "ks":
        col = PNK if e.get("level") == "alert" else GRN if e.get("level") == "ok" else YEL
        return "%s%s%s[KILL SWITCH]%s %s%s%s" % (t, col, BOLD, RST, col, e.get("msg"), RST)
    if k == "ban":
        return "%s%s[BAN]%s %s%s%s" % (t, PNK + BOLD, RST, WHT, e.get("ip"), RST)
    if k == "err":
        return "%s%serror %s%s" % (t, PNK + BOLD, e.get("msg"), RST)
    return "%s%ssys%s %s%s%s" % (t, SOF, RST, SOF, e.get("msg"), RST)


class ConsoleLog:
    """Prints the live wire to the console window through a queue, so a paused console never stalls the engine."""

    def __init__(self, enabled):
        self.enabled = bool(enabled and sys.stdout)
        self.q = collections.deque(maxlen=5000)
        self.ev = threading.Event()
        if self.enabled:
            try:
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
            enable_vt()
            threading.Thread(target=self._run, daemon=True, name="console").start()

    def push(self, e):
        if self.enabled:
            self.q.append(e)
            self.ev.set()

    def say(self, text):
        if self.enabled:
            self.q.append({"_raw": text})
            self.ev.set()

    def _run(self):
        while True:
            self.ev.wait()
            self.ev.clear()
            while self.q:
                try:
                    x = self.q.popleft()
                    sys.stdout.write((x["_raw"] if "_raw" in x else fmt_event(x)) + "\n")
                except Exception:
                    pass
            try:
                sys.stdout.flush()
            except Exception:
                pass


BANNER = r"""
   ___ ___ ___ ___    _____ _  _ ___   __      _____  ___ _    ___
  / __| __| __|   \  |_   _| || | __|  \ \    / / _ \| _ \ |  |   \
  \__ \ _|| _|| |) |   | | | __ | _|    \ \/\/ / (_) |   / |__| |) |
  |___/___|___|___/    |_| |_||_|___|    \_/\_/ \___/|_|_\____|___/
                                          // see who you share with
"""


# --------------------------------------------------------------------------- VPN adapters + kill switch

VPN_WORDS = ("nordlynx", "nordvpn", "nordwhisper", "wireguard", "openvpn", "tap-windows", "wintun", "proton", "mullvad", "expressvpn",
             "surfshark", "windscribe", "private internet access", "ivpn", "cyberghost", "tunnelbear", "hotspot shield",
             "vpn", "wg0", "tun0", "tun1", "ppp0")
NOT_VPN = ("miniport", "teredo", "isatap", "6to4", "loopback", "pseudo", "kernel debug", "bluetooth", "hyper-v",
           "virtualbox", "vmware", "wsl")


def _unicast(p):
    """The addresses in a Windows IP_ADAPTER_UNICAST_ADDRESS list."""
    class UA(ctypes.Structure):
        pass
    UA._fields_ = [("Length", ctypes.c_ulong), ("Flags", ctypes.c_ulong), ("Next", ctypes.c_void_p),
                   ("Sockaddr", ctypes.c_void_p), ("SockaddrLength", ctypes.c_int)]
    out = []
    while p and len(out) < 64:
        u = UA.from_address(p)
        raw = ctypes.string_at(u.Sockaddr, u.SockaddrLength) if u.Sockaddr else b""
        fam = int.from_bytes(raw[:2], "little")
        if fam == 2 and len(raw) >= 8:
            out.append(str(ipaddress.IPv4Address(raw[4:8])))
        elif fam == 23 and len(raw) >= 24:
            out.append(str(ipaddress.IPv6Address(raw[8:24])))
        p = u.Next
    return out


def list_adapters():
    """[{name, desc, guid, up}] for every network adapter (Windows: GetAdaptersAddresses; Linux: /sys/class/net)."""
    out = []
    if sys.platform == "win32":
        class IAA(ctypes.Structure):
            pass
        IAA._fields_ = [("Length", ctypes.c_ulong), ("IfIndex", ctypes.c_ulong), ("Next", ctypes.POINTER(IAA)),
                        ("AdapterName", ctypes.c_char_p), ("FirstUnicast", ctypes.c_void_p),
                        ("FirstAnycast", ctypes.c_void_p), ("FirstMulticast", ctypes.c_void_p),
                        ("FirstDns", ctypes.c_void_p), ("DnsSuffix", ctypes.c_wchar_p),
                        ("Description", ctypes.c_wchar_p), ("FriendlyName", ctypes.c_wchar_p),
                        ("PhysicalAddress", ctypes.c_ubyte * 8), ("PhysicalAddressLength", ctypes.c_ulong),
                        ("Flags", ctypes.c_ulong), ("Mtu", ctypes.c_ulong), ("IfType", ctypes.c_ulong),
                        ("OperStatus", ctypes.c_int)]
        fn = ctypes.windll.iphlpapi.GetAdaptersAddresses
        size = ctypes.c_ulong(32768)
        for _ in range(3):
            buf = ctypes.create_string_buffer(size.value)
            rc = fn(0, 0x000E, None, buf, ctypes.byref(size))      # skip anycast, multicast and DNS addresses
            if rc == 111:  # buffer too small
                continue
            if rc != 0:
                return out
            p = ctypes.cast(buf, ctypes.POINTER(IAA))
            while p:
                a = p.contents
                out.append({"name": a.FriendlyName or "", "desc": a.Description or "",
                            "guid": (a.AdapterName or b"").decode("ascii", "replace"), "up": a.OperStatus == 1,
                            "ppp": a.IfType == 23, "ips": _unicast(a.FirstUnicast)})
                p = a.Next
            return out
        return out
    base = "/sys/class/net"
    if os.path.isdir(base):
        for n in os.listdir(base):
            st = load_text(os.path.join(base, n, "operstate")).strip()
            out.append({"name": n, "desc": n, "guid": n, "up": st in ("up", "unknown")})
    return out


def load_text(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def is_vpn_adapter(a):
    s = (a["name"] + " " + a["desc"]).lower()
    return bool(a.get("ppp")) or any(w in s for w in VPN_WORDS) and not any(w in s for w in NOT_VPN)


def tcp_links():
    """[(pid, state, local ip, local port, remote ip, remote port)] for every TCP connection on this PC, the same list
    netstat shows. None where that can't be read (not Windows)."""
    if sys.platform != "win32":
        return None
    fn = ctypes.windll.iphlpapi.GetExtendedTcpTable
    port = lambda v: socket.ntohs(v & 0xFFFF)
    out = []
    for fam, row in ((2, 24), (23, 56)):
        size = ctypes.c_ulong(65536)
        for _ in range(6):
            buf = ctypes.create_string_buffer(size.value)
            rc = fn(buf, ctypes.byref(size), False, fam, 5, 0)      # TCP_TABLE_OWNER_PID_ALL
            if rc != 122:      # 122: more connections than fit, size now says how much is needed
                break
            size.value += 8192
        if rc != 0:
            if fam == 2:
                return None
            continue
        raw = buf.raw
        for i in range(int.from_bytes(raw[:4], "little")):
            r = raw[4 + i * row:4 + (i + 1) * row]
            if fam == 2:
                st, la, lp, ra, rp, pid = struct.unpack("<L4sL4sLL", r)
                out.append((pid, st, str(ipaddress.IPv4Address(la)), port(lp), str(ipaddress.IPv4Address(ra)), port(rp)))
            else:
                la, _, lp, ra, _, rp, st, pid = struct.unpack("<16sLL16sLLLL", r)
                la, ra = ipaddress.IPv6Address(la), ipaddress.IPv6Address(ra)
                out.append((pid, st, str(la.ipv4_mapped or la), port(lp), str(ra.ipv4_mapped or ra), port(rp)))
    return out


def process_path(pid):
    """The program a process runs, or "" if Windows won't say."""
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype, k.OpenProcess.argtypes = ctypes.c_void_p, [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_void_p]
    h = k.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        size = ctypes.c_ulong(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    finally:
        k.CloseHandle(h)


class _Proc(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("usage", ctypes.c_ulong), ("pid", ctypes.c_ulong), ("heap", ctypes.c_size_t),
                ("module", ctypes.c_ulong), ("threads", ctypes.c_ulong), ("parent", ctypes.c_ulong), ("prio", ctypes.c_long),
                ("flags", ctypes.c_ulong), ("name", ctypes.c_wchar * 260)]


def running():
    """[(name, pid)] of every program that's running, with any letters in its name (tasklist's answer loses some)."""
    if sys.platform != "win32":
        return []
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype, k.CreateToolhelp32Snapshot.argtypes = ctypes.c_void_p, [ctypes.c_ulong, ctypes.c_ulong]
    for f in (k.Process32FirstW, k.Process32NextW):
        f.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h, out = k.CreateToolhelp32Snapshot(2, 0), []      # TH32CS_SNAPPROCESS
    if h in (None, ctypes.c_void_p(-1).value):
        return []
    try:
        p = _Proc(size=ctypes.sizeof(_Proc))
        more = k.Process32FirstW(h, ctypes.byref(p))
        while more:
            out.append((p.name, p.pid))
            more = k.Process32NextW(h, ctypes.byref(p))
    finally:
        k.CloseHandle(h)
    return out


class Routes:
    """Which network adapter qBittorrent's connections really use. That's what decides which address peers see. A website
    can only tell what this app's own traffic looks like, and VPN apps can send some programs around the tunnel."""
    LISTEN, OPEN = 2, (3, 4, 5)      # OPEN: connecting, being connected to, connected

    def __init__(self, eng):
        self.eng, self.pid = eng, None
        self.first, self.vpn_since, self.had_vpn, self.bad = {}, None, None, 0

    def _find(self, links):
        """qBittorrent's process: the one that answers at its Web UI address, if that's on this PC."""
        try:
            u = urllib.parse.urlsplit(self.eng.src.url)
            port = u.port or (443 if u.scheme == "https" else 80)
        except (AttributeError, ValueError):
            return None, None
        if u.hostname not in ("127.0.0.1", "localhost", "::1"):
            return None, None
        for pid, st, la, lp, _, _ in links:
            if st == self.LISTEN and lp == port and la in ("127.0.0.1", "0.0.0.0", "::", "::1"):
                if self.pid != pid:
                    path = process_path(pid)
                    if path and "qbittorrent" not in os.path.basename(path).lower():
                        return None, None      # Docker, WSL or a reverse proxy: its own connections aren't the torrents'
                    self.pid = pid
                return pid, port
        return None, None

    def read(self, adapters, is_vpn):
        """{"vpn": connections through a VPN adapter, "other": {adapter: connections around it}, "sure": bool}, or None if it
        can't be told on this PC."""
        links = tcp_links()
        pid, web = self._find(links) if links else (None, None)
        if pid is None:
            self.bad = 0
            return None
        t, by_ip = now(), {ip: a for a in adapters for ip in a.get("ips", ())}
        up = any(a["up"] and is_vpn(a) for a in adapters)
        if up and self.had_vpn is False:
            self.vpn_since = t
        elif not up:
            self.vpn_since = None
        self.had_vpn = up
        cur, vpn, other = {}, 0, collections.Counter()
        for p, st, la, lp, ra, rp in links:
            if p != pid or st not in self.OPEN or lp == web or not is_public(ra) or la not in by_ip:
                continue
            key = (la, lp, ra, rp)
            cur[key] = first = self.first.get(key, t)
            if is_vpn(by_ip[la]):
                vpn += 1
            elif self.vpn_since and first < self.vpn_since and t - self.vpn_since < 300:
                pass      # opened before the VPN connected: these die on their own, new ones go through the VPN
            else:
                other[by_ip[la]["name"]] += 1
        self.first = cur
        self.bad = self.bad + 1 if other else 0
        return {"vpn": vpn, "other": dict(other), "sure": self.bad >= 2}      # seen twice in a row, 2 s apart


class KillSwitch:
    """Watches the VPN. If it drops while armed, stops every running torrent in qBittorrent (and can restart them)."""

    def __init__(self, eng, cfg):
        self.eng = eng
        self.armed = bool(cfg.get("armed", False))
        self.resume = bool(cfg.get("resume", True))
        self.iface = cfg.get("iface", "")
        self.check_ip = bool(cfg.get("check_ip", True))
        self.tripped, self.reason, self.stopped = False, None, []
        self.trip_t = None
        self.healthy_since = None
        self.adapter = None
        self.adapters = []
        self.vpn_ok = None
        self.log = collections.deque(maxlen=60)
        self.trips = 0
        self.why = None
        self.last_name = cfg.get("last_adapter")
        self.routes = Routes(eng)
        self.shield = {"state": "unknown", "why": "not checked yet", "basis": None, "outside": False}
        self.net, self.trip_net, self.trip_leak, self.retry = None, None, False, False
        self.armed_since = now() if self.armed else None
        self.start_failed = False

    def config(self):
        return {"armed": self.armed, "resume": self.resume, "iface": self.iface, "check_ip": self.check_ip,
                "last_adapter": self.last_name}

    HAND = ("tripped", "reason", "stopped", "trip_t", "trips", "trip_leak", "retry", "armed_since", "net", "trip_net")

    def hand_over(self):
        """For the next version when the app updates itself: which torrents were stopped, and why."""
        return {k: getattr(self, k) for k in self.HAND}

    def take_over(self, d):
        nets = lambda v: None if v is None else tuple((str(g), tuple(str(i) for i in ips)) for g, ips in v)
        try:
            v = {k: d[k] for k in self.HAND}
            v["net"], v["trip_net"], v["stopped"] = nets(v["net"]), nets(v["trip_net"]), [str(h) for h in v["stopped"]]
        except (KeyError, TypeError, ValueError):
            return
        for k in self.HAND:
            setattr(self, k, v[k])

    def _note(self, level, msg):
        self.log.append({"t": now(), "level": level, "msg": msg})
        self.eng.emit("ks", level=level, msg=msg)

    def _target(self):
        pr = self.eng.prefs or {}
        # the adapter you picked, else the one qBittorrent is bound to (friendly name, then its internal id)
        for want, strict in ((self.iface, True), (pr.get("current_interface_name"), True),
                             (pr.get("current_network_interface"), False)):
            said = (want or "").strip()
            want = said.lower().strip("{}")
            if not want:
                continue
            for a in self.adapters:
                if want in (a["name"].lower(), a["desc"].lower(), a["guid"].lower().strip("{}")):
                    return a
            if strict and self.adapters:
                return {"name": said, "desc": "adapter not found", "guid": "", "up": False}
        vpns = [a for a in self.adapters if is_vpn_adapter(a)]
        up = [a for a in vpns if a["up"]]
        a = (up or vpns or [None])[0]
        if a is None and self.last_name:
            return {"name": self.last_name, "desc": "adapter disappeared", "guid": "", "up": False}
        return a

    def check(self):
        try:
            self.adapters = self.eng.src.adapters() if self.eng.demo else list_adapters()
        except Exception:
            self.adapters = []
        a = self._target()
        self.adapter = a
        if a and a.get("guid") and a["up"] and a["name"] != self.last_name:
            self.last_name = a["name"]
            self.eng.save_cfg()
        net = tuple(sorted((x["guid"], tuple(ip for ip in x.get("ips", ()) if ":" not in ip)) for x in self.adapters
                           if x["up"] and x.get("ips")))
        if net != self.net:      # connected, disconnected or switched: what we knew about the public IP is out of date
            if self.net is not None:
                self.eng.own_changed()
            self.net, self.trip_net = net, None
        sh = self._look()
        if self.tripped and self.trip_leak and net == self.trip_net and sh["basis"] not in ("bound", "links"):
            # stopped torrents have no connections to look at, and nothing changed since: starting them would leak again
            sh = dict(sh, state="leak", basis="links", why="torrents went around the VPN, so they stay stopped until you lock "
                                                          "qBittorrent to the VPN or reconnect it")
        self.shield = sh
        adapter_ok = None if a is None else a["up"]
        if adapter_ok is False:
            ok, why = False, "VPN adapter '%s' is down" % a["name"]
        elif sh["state"] in ("leak", "home") and (self.check_ip or self.tripped and self.trip_leak):
            ok, why = False, sh["why"]
        elif sh["state"] == "vpn":
            ok, why = True, sh["why"]
        elif adapter_ok:
            ok, why = True, "%s is up · %s" % (a["name"], sh["why"])
        else:
            ok, why = None, "no VPN adapter found · " + sh["why"]
        self.vpn_ok, self.why = ok, why
        if self.armed and ok is False and not self.tripped:
            self.trip_leak, self.trip_net = adapter_ok is not False and sh["state"] == "leak", net
            self._trip(why)
        elif self.tripped and ok:
            if self.healthy_since is None:
                self.healthy_since = now()
                self._note("info", "VPN looks healthy again; waiting 15 s before doing anything")
            elif now() - self.healthy_since >= 15:
                self._recover()
        elif not ok:
            self.healthy_since = None
            if self.tripped and (self.retry or ok is False):
                self._stop_again()

    def is_vpn(self, a):
        return is_vpn_adapter(a) or bool(self.iface) and a["name"] == self.iface

    def bound(self):
        """The VPN adapter qBittorrent is locked to, if it's locked to one that's up."""
        pr = self.eng.prefs or {}
        want = {(pr.get(k) or "").lower().strip().strip("{}") for k in ("current_interface_name", "current_network_interface")}
        want.discard("")
        for a in self.adapters:
            if a["up"] and self.is_vpn(a) and want & {a["name"].lower(), a["desc"].lower(), a["guid"].lower().strip("{}")}:
                return a["name"]
        return None

    def _look(self):
        """What peers see, from the best evidence there is: the adapter qBittorrent is locked to, then the one its
        connections use, and only then this PC's public IP. state is vpn, leak (around a VPN that's on), home (no VPN) or
        unknown. outside: this app's own traffic goes around the VPN, so its public IP isn't the one your peers see."""
        e = self.eng
        vpn = next((a["name"] for a in self.adapters if a["up"] and self.is_vpn(a)), None)
        r = None if e.demo else self.routes.read(self.adapters, self.is_vpn)
        own, kind = e.own_fresh(), e.own_kind()
        out = bool(vpn and own and kind == "home")
        say = lambda state, why, basis: {"state": state, "why": why, "basis": basis, "outside": out, "links": r}
        b = self.bound()
        if b:
            return say("vpn", "qBittorrent is locked to %s" % b, "bound")
        if r and r["other"] and vpn:
            if not r["sure"]:      # look again in 2 s before saying so
                return dict(self.shield, links=r)
            n = sum(r["other"].values())
            return say("leak", "%d of qBittorrent's connections go%s out through %s, around %s" % (
                n, "es" if n == 1 else "", " and ".join(sorted(r["other"])), vpn), "links")
        if r and r["vpn"]:
            return say("vpn", "qBittorrent's connections go through %s" % vpn, "links")
        if own and kind == "vpn":
            return say("vpn", "public IP %s belongs to your VPN" % mask_ip(own["query"]), "ip")
        if own and r is not None and vpn:
            return say("unknown", "no torrent connections to check right now", None)
        if own and e.own_bad >= 2:
            return say("home", "public IP %s is not a VPN address (%s)" % (mask_ip(own["query"]), own.get("isp") or "unknown network"), "ip")
        return say("unknown", "checking the public IP" if e.own_fail < 2 else "the public IP can't be checked right now" if e.geo_enabled
                   else "public IP checks are off (--no-geo)", None)

    def _active_hashes(self):
        idle = ("pausedUP", "pausedDL", "stoppedUP", "stoppedDL", "error", "missingFiles")      # "moving" still talks to peers
        return [h for h, t in self.eng.torrents.items() if t.get("state") not in idle]

    def _trip(self, why):
        hashes = self._active_hashes()
        self.tripped, self.reason, self.trip_t, self.trips = True, why, now(), self.trips + 1
        self.healthy_since, self.retry = None, False
        try:
            if hashes:
                self.eng.src.stop(hashes)
            self.stopped = hashes
            self._note("alert", "TRIPPED: %s → stopped %s" % (why, many(len(hashes), "torrent")))
        except Exception as e:
            self.retry = True
            self._note("alert", "TRIPPED: %s, but stopping torrents failed: %s. Trying again every 2 s" % (why, e))

    def _stop_again(self):
        """As long as the VPN is away: stop what couldn't be stopped at first, and what was added or started since."""
        hashes = self._active_hashes()
        new = [h for h in hashes if h not in self.stopped]
        try:
            if hashes:
                self.eng.src.stop(hashes)
        except Exception:
            return
        self.stopped = self.stopped + new
        if self.retry:
            self._note("alert", "stopped %s after trying again" % many(len(hashes), "torrent"))
        elif new:
            self._note("alert", "stopped %s: the VPN is still away" % many(len(new), "more torrent"))
        self.retry = False

    def _recover(self):
        n = len(self.stopped)
        if self.resume and self.stopped:
            try:
                self.eng.src.start(self.stopped)
                self._note("ok", "VPN back for 15 s → restarted the %s it had stopped" % many(n, "torrent"))
            except Exception as e:      # stay tripped, so the next check tries again
                if not self.start_failed:
                    self._note("alert", "restarting torrents failed: %s. Trying again every 2 s" % e)
                self.start_failed = True
                return
        elif not n:
            self._note("ok", "VPN back. There were no torrents to restart")
        else:
            self._note("ok", "VPN back. %s stopped (auto-restart is off)" % many(n, "torrent stays", "torrents stay"))
        self.tripped, self.stopped, self.healthy_since, self.start_failed = False, [], None, False

    def set(self, d):
        if d.get("forget"):
            self.last_name = None
        if "armed" in d:
            a = bool(d["armed"])
            if a != self.armed:
                self.armed = a
                self.armed_since = now() if a else None
                off = "turned off by you; stopped torrents left as they are" if self.tripped else "disarmed"
                self._note("ok" if a else "info", "armed: torrents stop if the VPN drops" if a else off)
                if not a:      # or it would go on stopping them
                    self.tripped, self.stopped, self.healthy_since, self.start_failed = False, [], None, False
        for k in ("resume", "check_ip"):
            if k in d:
                setattr(self, k, bool(d[k]))
        if "iface" in d:
            self.iface = str(d["iface"])[:120]
        if d.get("reset") and self.tripped:
            self._note("info", "reset by you; stopped torrents left as they are")
            self.tripped, self.stopped = False, []
        self.eng.save_cfg()

    def status(self):
        a = self.adapter
        return dict(self.config(), tripped=self.tripped, reason=self.reason, trip_t=self.trip_t, stopped=len(self.stopped),
                    vpn_ok=self.vpn_ok, why=getattr(self, "why", None), trips=self.trips, armed_since=self.armed_since,
                    adapter=a, adapters=[x for x in self.adapters if is_vpn_adapter(x) or x is a][:12], shield=self.shield,
                    log=list(self.log)[-25:], healthy_since=self.healthy_since)


# --------------------------------------------------------------------------- engine


GEO_KEEP = 50000       # saved locations of peers, newest first
GLOBE_WINDOW = 60      # a country counts towards the globe for a minute after data last moved there
GLOBE_HOLD_PCT = 25    # "Hold The Globe" needs at least this much


def _addr(k):
    """The address in a peer's key, "ip:port", for answers that leave either out."""
    ip, _, port = k.rpartition(":")
    return {"ip": ip.strip("[]"), "port": int(port) if port.isdigit() else 0}


class Engine:
    def __init__(self, src, args):
        self.src = src
        self.demo = src.demo
        self.args = args
        self.lock = threading.RLock()
        self.torrents, self.server, self.md_rid, self.md_primed = {}, {}, 0, False
        self.fetching = set()      # torrents that were seen downloading
        self.tabs = {}
        self.conns = {}
        self.ipmeta = {}
        self.events = collections.deque(maxlen=5000)
        self.seq = 0
        self.pending, self.leeches = [], []
        self.selected = "all"
        self.hist = collections.deque(maxlen=600)
        self.churn = collections.deque(maxlen=5000)
        self.durations = collections.deque(maxlen=1000)
        self.props, self.trackers, self.pieces = {}, [], None
        self.prefs, self.qb_version, self.api_version = {}, "", ""
        self.own, self.shield_since = None, None      # own: the last public IP that was found
        self.own_t, self.own_fail, self.own_bad, self.own_next, self.own_busy, self.own_gen = 0, 0, 0, 0, False, 0
        self.error = self.save_err = None
        self.rr = 0
        self.started = now()
        self.clock, self.t = now() - ticking(), now()      # t: when this round began
        self.ticks = 0
        self.tick_ms = collections.deque(maxlen=120)
        self.timers = collections.defaultdict(float)
        self.stats = collections.Counter()
        self.home = args.home_obj
        self.ach = Achievements(None if self.demo else os.path.join(data_dir(), "achievements.json"))
        self.geo_enabled = not args.no_geo
        self.geo_cache_path = None if self.demo else os.path.join(data_dir(), "geo-cache.json")
        self.geo_cache = {} if self.demo else load_json(self.geo_cache_path, {})
        self.geo_new = 0
        self.geo_q = collections.OrderedDict()
        self.geo_api = None if self.demo else IpApiGeo()
        self.pinger = None if (self.demo or args.no_ping) else Pinger()
        self.ping_pool = concurrent.futures.ThreadPoolExecutor(4, thread_name_prefix="ping")
        self.rdns_pool = concurrent.futures.ThreadPoolExecutor(6, thread_name_prefix="rdns")
        self.ping_inflight = set()
        self.rdns_inflight = set()
        self.console = ConsoleLog(not args.quiet)
        self.cfg = args.cfg
        self.ks = KillSwitch(self, self.cfg.get("killswitch", {}))
        self.autoban = bool(self.cfg.get("autoban", False))
        self.bans = collections.deque(maxlen=300)
        self.ip_hist = collections.deque(maxlen=60)
        self.live_cc, self.live_tz, self.hold_since, self.shore_since, self.globe_t = {}, {}, None, None, 0
        self.plus = Plus(self)
        self.places = Places(self)
        self.qbsetup = QbSetup(self)
        self.upd, self.page_t = Updater(self), 0      # page_t: when a dashboard last asked for news
        self.emit("sys", msg="Seed the World %s online · %s" % (VERSION, "demo swarm" if self.demo else "qBittorrent " + args.qb))
        if args.no_geo:
            self.emit("sys", msg="geo lookups off (--no-geo): countries come from qBittorrent, no city/ISP")
        if self.ach.relocked:
            self.emit("sys", msg="achievements are much harder now: %d tiers are locked again, everything you've counted "
                                 "so far still counts" % self.ach.relocked)

    def emit(self, kind, **kw):
        with self.lock:
            self.seq += 1
            kw.update({"s": self.seq, "t": round(now(), 2), "k": kind})
            self.events.append(kw)
            self.stats["events"] += 1
        self.console.push(kw)
        pl = getattr(self, "plus", None)
        if pl:
            pl.on_event(kind, kw)
        tr = getattr(self, "tray", None)
        if tr:
            tr.on_event(kind, kw)

    def save_cfg(self):
        if self.demo or not self.args.cfg_path:
            return
        self.cfg["killswitch"] = self.ks.config()
        self.cfg["autoban"] = self.autoban
        self._saving(lambda: save_json(self.args.cfg_path, self.cfg))

    def _saving(self, fn):
        """One file written, or said once why not: a full disk, a blocked folder."""
        try:
            fn()
            return True
        except Exception as x:
            if not isinstance(x, OSError):
                traceback.print_exc()
            why = getattr(x, "strerror", None) or str(x)
            if self.save_err != why:
                self.save_err = why
                self.emit("err", msg="can't save your settings and progress in %s: %s" % (data_dir(), why))
            return False

    def use_qb(self, url, user, pw):
        """Switch to (or reconnect to) a qBittorrent Web UI and remember it, password encrypted."""
        qb = QBittorrent(url, user or None, pw or None)
        with self.lock:
            self.src = qb
            self.md_rid, self.md_primed, self.tabs, self.conns = 0, False, {}, {}
            self.qb_version = ""
            self.timers["prefs"], self.plus.rss_seen = 0, ({}, {})
            if url.rstrip("/") != str(self.args.qb or "").rstrip("/"):
                self.plus.new_qb, self.plus.last_ul, self.plus.last_dl = True, None, None
        self.args.qb = url
        self.cfg["qb"] = {"url": url, "user": user or "", "pw_s": seal(pw) if pw else ""}
        self.save_cfg()

    def torrent_name(self, h):
        return (self.torrents.get(h) or {}).get("name", "?")

    # -- main loop
    def run(self):
        while True:
            t0 = ticking()
            try:
                self._clock_set()
                self.tick()
                if self.error:
                    self.emit("sys", msg="connection to qBittorrent restored")
                self.error = None
            except QbError as e:
                if self.error != str(e):
                    self.emit("err", msg=str(e))
                self.error = str(e)
            except RuntimeError as e:
                if "interpreter shutdown" in str(e):  # Ctrl-C while a tick was running: just stop
                    return
                traceback.print_exc()
                self.error = "internal error: %s" % e
            except Exception as e:  # keep the loop alive no matter what
                traceback.print_exc()
                self.error = "internal error: %s" % e
            el = ticking() - t0
            self.tick_ms.append(el * 1000)
            time.sleep(max(0.05, 1.0 - el))

    def _clock_set(self):
        """Did somebody set the PC's clock? Windows does it too, minutes after a start next to Linux. Every moment this app
        measures from moves along, or the kill switch would wait hours for its next look."""
        clock = now() - ticking()
        d, self.clock = clock - self.clock, clock
        if abs(d) < 2:
            return
        ks, pl, t = self.ks, self.plus, now()
        mv = lambda v: v and min(v + d, t)      # never into the future: it may have been noted after the clock was set
        with self.lock:
            self.own_next = self.upd.next = 0
            for x, names in ((self, "own_t started shield_since hold_since shore_since globe_t page_t"),
                             (ks, "healthy_since trip_t armed_since"), (ks.routes, "vpn_since"), (self.ach, "last_tick"),
                             (self.upd, "checked"), (self.places, "tried")):
                for n in names.split():
                    setattr(x, n, mv(getattr(x, n)))
            for x in (self.timers, pl.timers, pl.hr_t, ks.routes.first, self.live_tz):
                x.update({k: mv(v) for k, v in x.items()})
            self.live_cc = {cc: tuple(mv(v) for v in x) for cc, x in self.live_cc.items()}
            for m in self.ipmeta.values():
                m.update({k: mv(m[k]) for k in ("first", "left", "ping_t") if k in m})
            for c in list(self.conns.values()) + list(pl.trk.values()):
                k = "t0" if "t0" in c else "t"
                c[k] = mv(c[k])
            pl.bl_retry.clear()
            for c in self.conns.values():
                if c.get("full"):
                    c["full"] = (mv(c["full"][0]), c["full"][1])
            for x in [self.churn, self.pending, self.hist] + [c[k] for c in self.conns.values() for k in ("prog", "hist")]:
                for i, v in enumerate(list(x)):
                    x[i] = (mv(v[0]),) + tuple(v[1:])

    def tick(self):
        t = self.t = now()
        self.ticks += 1
        md = self.src.call("sync/maindata", {"rid": self.md_rid})
        with self.lock:
            self._apply_maindata(md)
        if t - self.timers["ks"] >= 2:      # first of all: whatever goes wrong below, the kill switch keeps watching
            self.timers["ks"] = t
            with self.lock:
                self.ks.check()
                on = self.ks.shield["state"] == "vpn" and self.ks.vpn_ok is not False
                self.shield_since = (self.shield_since or t) if on else None
        for h in self._choose_hashes():
            # rid 0, the whole list every time: qBittorrent remembers only one last answer for all torrents together, so its
            # "what changed since" can be measured against another torrent's peers
            try:
                r = self.src.call("sync/torrentPeers", {"hash": h, "rid": 0})
            except QbError as x:
                if "not found" in str(x):      # removed in the last moment: the next list won't have it
                    continue
                raise
            with self.lock:
                self._apply_peers(h, r)
        with self.lock:
            self._flush_pending()
            self._schedule_pings()
            self._globe_tick()
            ss = self.server
            self.hist.append((round(t, 1), ss.get("dl_info_speed", 0), ss.get("up_info_speed", 0)))
            leeches, self.leeches = self.leeches, []
        if leeches:
            self.ban(leeches, auto=True)
        sel = self.selected
        if sel != "all" and sel in self.torrents and (t - self.timers["pieces"] > 2 or (self.pieces or [None])[0] != sel):
            self.timers["pieces"] = t
            try:
                self.pieces = (sel, self.src.call("torrents/pieceStates", {"hash": sel}))
            except QbError:
                self.pieces = None
        if t - self.timers["props"] > 10 or self.props.get("_h") != sel:
            self.timers["props"] = t
            if sel != "all" and sel in self.torrents:
                try:
                    p = self.src.call("torrents/properties", {"hash": sel})
                    p["_h"] = sel
                    self.props = p
                    self.trackers = self.src.call("torrents/trackers", {"hash": sel})
                except QbError:
                    pass
            else:
                self.props, self.trackers = {"_h": sel}, []
        if t - self.timers["prefs"] > 60:
            self.timers["prefs"] = t
            try:
                self.prefs = self.src.call("app/preferences")
                if not self.qb_version:
                    self.qb_version = self.src.call("app/version", raw=True)
                    self.api_version = self.src.call("app/webapiVersion", raw=True)
                    self.emit("sys", msg="qBittorrent %s · Web API %s · %d torrents" % (
                        self.qb_version, self.api_version, len(self.torrents)))
            except QbError:
                pass
        if not self.own_busy and t >= min(self.own_next, self.timers["own"] + 20 if self.ks.armed else self.own_next):
            self.timers["own"], self.own_next, self.own_busy = t, t + 300, True
            threading.Thread(target=self._refresh_own, daemon=True).start()
        if t - self.timers["ach"] > 3:
            self.timers["ach"] = t
            with self.lock:
                if self.ach.need_geo and self.home:
                    self.ach.fill_geo(self.geo_cache, self.home)
                for ev in self.ach.on_tick(self, self.peer_views("all")):
                    self.emit(ev.pop("k"), **ev)
        try:
            self.plus.tick(t)
        except QbError as x:
            self.emit("err", msg="Plus: %s" % x)
        except Exception:
            traceback.print_exc()
        if t - self.timers["pod"] > 60 and self.ticks > 5:
            self.timers["pod"] = t
            self.places.today()
        if t - self.timers["save"] > 30:
            self.timers["save"] = t
            self.save()
        if t - self.timers["tidy"] > 300:
            self.timers["tidy"] = t
            self._tidy()

    # -- the globe meter: countries data moved to or from in the last minute
    def _globe_tick(self):
        t = now()
        for tab in self.tabs.values():
            for k, p in tab.get("peers", {}).items():
                up, dl = p.get("up_speed") or 0, p.get("dl_speed") or 0
                if not up and not dl:
                    continue
                g = (self.ipmeta.get(p.get("ip") or k.rsplit(":", 1)[0].strip("[]")) or {}).get("geo") or {}
                cc = (p.get("country_code") or g.get("countryCode") or "").upper()
                if cc not in COUNTRIES:
                    continue
                old = self.live_cc.get(cc) or (0, 0)
                self.live_cc[cc] = (t if up else old[0], t if dl else old[1])
                if g.get("offset") is not None:
                    self.live_tz[tz_hour(g["offset"])] = t
        self.live_cc = {cc: x for cc, x in self.live_cc.items() if t - max(x) <= GLOBE_WINDOW}
        self.live_tz = {o: x for o, x in self.live_tz.items() if t - x <= GLOBE_WINDOW}
        if t - self.globe_t > GLOBE_WINDOW:      # the PC slept or qBittorrent was away: that's a break
            self.hold_since = self.shore_since = None
        self.globe_t = t
        self.hold_since = (self.hold_since or t) if land_pct(self.live_cc) >= GLOBE_HOLD_PCT else None
        self.shore_since = (self.shore_since or t) if self._shores(self.live_cc) == len(CONTINENT_FAMS) else None

    @staticmethod
    def _shores(ccs):
        return len({COUNTRIES[cc].get("ct") for cc in ccs} & set(CONTINENT_FAMS))

    def globe_view(self):
        t = now()
        live = {cc: x for cc, x in self.live_cc.items() if t - max(x) <= GLOBE_WINDOW}
        pct = land_pct(live)
        best = max(self.ach.vals.get("globe_pct") or 0, pct)
        return {"pct": pct, "cc": sorted(live), "up": sorted(cc for cc, x in live.items() if t - x[0] <= GLOBE_WINDOW),
                "ct": self._shores(live),
                "tz": sum(1 for x in self.live_tz.values() if t - x <= GLOBE_WINDOW),
                "hold": t - self.hold_since if self.hold_since and pct >= GLOBE_HOLD_PCT else 0,
                "shore": t - self.shore_since if self.shore_since and self._shores(live) == len(CONTINENT_FAMS) else 0,
                "best": best, "next": next((g for g in GLOBE_GOALS if g > best), None)}

    def save(self, everything=False):
        """Every 30 s, and with everything=True when quitting. One file that can't be written doesn't stop the others."""
        fns = (self.ach.save, lambda: self.plus.save(everything=everything), self.places.save, lambda: self._save_geo(everything))
        if all([self._saving(fn) for fn in fns]) and self.save_err:
            self.save_err = None
            self.emit("sys", msg="saving works again")
            self.save_cfg()

    def _save_geo(self, force):
        # megabytes of locations that can always be looked up again: every 10 minutes is plenty
        if not self.geo_cache_path or not self.geo_new or (not force and now() - self.timers["geo_save"] < 600):
            return
        with self.lock:
            self.timers["geo_save"], self.geo_new = now(), 0
            items = dict(self.geo_cache)
        save_json(self.geo_cache_path, items)

    def _tidy(self):
        """Forget the details of peers that left over an hour ago. Without this, months of seeding (and a million peers)
        would fill the memory. Lifetime counts, profiles and saved locations aren't touched."""
        with self.lock:
            live = {c["ip"] for c in self.conns.values()}
            t = now()
            for ip in [ip for ip, m in self.ipmeta.items() if ip not in live and t - m.get("left", m["first"]) > 3600]:
                self.ipmeta.pop(ip, None)
                self.geo_q.pop(ip, None)
            if len(self.geo_cache) > GEO_KEEP:
                self.geo_cache = dict(sorted(self.geo_cache.items(), key=lambda kv: kv[1].get("_t", 0))[-GEO_KEEP * 9 // 10:])

    def _apply_maindata(self, md):
        full = md.get("full_update")
        old_all = self.torrents
        new = {} if full else self.torrents
        for h, d in (md.get("torrents") or {}).items():
            prev = old_all.get(h)
            base = dict(prev or {})
            base.update(d)
            base["hash"] = h
            for k in ("size", "total_size"):      # -1: a magnet link that's still looking for its info
                base[k] = max(0, base.get(k) or 0)
            if (base.get("progress") or 0) < 1 and base.get("state") in (
                    "downloading", "stalledDL", "forcedDL", "metaDL", "forcedMetaDL", "queuedDL"):
                self.fetching.add(h)
            # A small torrent can start and finish between two looks, so data coming in counts as downloading too. A recheck
            # of a finished torrent also climbs to 100%, but nothing is downloaded
            before = (prev.get("progress") or 0) < 1 if prev else self.md_primed and now() - (base.get("completion_on") or 0) < 600
            came_in = (base.get("downloaded") or 0) > ((prev or {}).get("downloaded") or 0)
            finished = before and (base.get("progress") or 0) >= 1 and (h in self.fetching or came_in)
            if prev is None and self.md_primed:
                self.emit("torrent", msg="torrent added", name=base.get("name"), h=h)
            if finished:
                self.fetching.discard(h)
                self.emit("torrent", msg="download complete", name=base.get("name"), h=h)
                self.plus.on_complete(h, base.get("name"))
                for ev in self.ach.finish(base.get("name"), h):
                    self.emit(ev.pop("k"), **ev)
            new[h] = base
        if full:
            for h in old_all:
                if h not in new:
                    self._drop_torrent(h)
        for h in md.get("torrents_removed") or []:
            new.pop(h, None)
            self._drop_torrent(h)
        self.torrents = new
        if full:
            self.server = dict(md.get("server_state") or {})
        else:
            self.server.update(md.get("server_state") or {})
        self.md_rid = md.get("rid", 0)
        self.md_primed = True

    def _drop_torrent(self, h):
        self.fetching.discard(h)
        tab = self.tabs.pop(h, None)
        if tab:
            for k in list(tab["peers"]):
                self.conns.pop((h, k), None)

    def _choose_hashes(self):
        with self.lock:
            active = sorted(h for h, t in self.torrents.items()
                            if (t.get("num_seeds") or 0) + (t.get("num_leechs") or 0) > 0
                            or (h in self.tabs and self.tabs[h]["peers"]))
            out = []
            sel = self.selected
            if sel != "all" and sel in self.torrents:
                out.append(sel)
            rest = [h for h in active if h not in out]
            budget = 8 if sel == "all" else 4
            if len(rest) <= budget:
                out += rest
            else:
                for i in range(budget):
                    out.append(rest[(self.rr + i) % len(rest)])
                self.rr = (self.rr + budget) % len(rest)
            return out

    def _apply_peers(self, h, r):
        t = self.t
        tab = self.tabs.setdefault(h, {"rid": 0, "peers": {}})
        old = tab["peers"]
        before = set(old)
        if r.get("full_update"):
            cur = {}
            for k, d in (r.get("peers") or {}).items():
                m = dict(old.get(k) or _addr(k))
                m.update(d)
                cur[k] = m
            removed = {k: old[k] for k in before if k not in cur}
        else:
            cur = old
            for k, d in (r.get("peers") or {}).items():
                if k in cur:
                    cur[k].update(d)
                else:
                    cur[k] = dict(_addr(k), **d)
            removed = {}
            for k in r.get("peers_removed") or []:
                if k in cur:
                    removed[k] = cur.pop(k)
        tab["peers"] = cur
        tab["rid"] = r.get("rid", 0)
        for k, p in removed.items():
            self._on_disconnect(h, k, p)
        for k, p in cur.items():
            c = self.conns.get((h, k))
            if c is None:
                self._on_connect(h, k, p)
                c = self.conns[(h, k)]
            dl, ul = p.get("dl_speed") or 0, p.get("up_speed") or 0
            c["peak_dl"] = max(c["peak_dl"], dl)
            c["peak_ul"] = max(c["peak_ul"], ul)
            c["hist"].append((round(t, 1), dl, ul))
            pg = p.get("progress") or 0
            if not c["prog"] or abs(pg - c["prog"][-1][1]) > 1e-9 or t - c["prog"][-1][0] > 30:
                c["prog"].append((t, pg))

    def _on_connect(self, h, k, p):
        t = self.t
        ip = p.get("ip") or k.rsplit(":", 1)[0].strip("[]")
        self.conns[(h, k)] = {"h": h, "k": k, "ip": ip, "t0": t, "peak_dl": 0, "peak_ul": 0,
                              "hist": collections.deque(maxlen=180), "prog": collections.deque(maxlen=60)}
        m = self.ipmeta.get(ip)
        if m is None:
            m = self.ipmeta[ip] = {"first": t, "conns": 0, "torrents": set(), "geo": None, "host": None,
                                   "host_done": False, "ping": None, "ping_t": 0, "pings": collections.deque(maxlen=30)}
            cached = self.geo_cache.get(ip)
            if cached and t - cached.get("_t", 0) < 30 * 86400:
                m["geo"] = cached
                self.stats["geo_cache_hits"] += 1
            elif self.geo_enabled and (self.demo or is_public(ip)):
                self.geo_q[ip] = t
            else:
                m["geo"] = {"status": "skipped"}
        m["conns"] += 1
        m["torrents"].add(h)
        self.plus.on_connect(ip, h)
        self.ach.note_ip(ip)
        self.churn.append((t, 1))
        self.stats["connects"] += 1
        self.pending.append((t, h, k))
        if not m["host_done"] and ip not in self.rdns_inflight:
            self.rdns_inflight.add(ip)
            self.rdns_pool.submit(self._do_rdns, ip)

    def _on_disconnect(self, h, k, p):
        c = self.conns.pop((h, k), None)
        t = self.t
        dur = t - c["t0"] if c else 0
        self.durations.append(dur)
        self.churn.append((t, -1))
        self.stats["disconnects"] += 1
        self.pending = [x for x in self.pending if not (x[1] == h and x[2] == k)]
        ip = p.get("ip") or k.rsplit(":", 1)[0].strip("[]")
        self.plus.on_disconnect(ip, (p.get("downloaded") or 0) + (p.get("uploaded") or 0))
        m = self.ipmeta.get(ip) or {}
        m["left"] = t
        g = m.get("geo") or {}
        self.emit("disc", ip=ip, port=p.get("port"), h=h, key=k, rx=p.get("downloaded") or 0,
                  tx=p.get("uploaded") or 0, dur=round(dur), city=g.get("city"),
                  cc=(p.get("country_code") or g.get("countryCode") or "").upper())

    def _flush_pending(self):
        t = now()
        keep = []
        for item in self.pending:
            ct, h, k = item
            p = (self.tabs.get(h) or {}).get("peers", {}).get(k)
            if p is None:
                continue
            m = self.ipmeta.get(p.get("ip")) or {}
            if m.get("geo") is None and t - ct < 8:
                keep.append(item)
                continue
            pv = self._peer_view(h, k, p, t)
            self.emit("conn", ip=pv["ip"], port=pv["port"], h=h, key=k, city=pv.get("city"), cc=pv.get("cc"),
                      cl=pv.get("cl"), enc=pv["enc"], utp=pv["utp"], inc="I" in pv["fl"], src=pv["src"],
                      isp=pv.get("isp"), prx=pv.get("prx"), dc=pv.get("dc"))
            for ev in self.ach.on_connection(pv, self.conn_record(pv), self.torrent_name(h), self.home):
                self.emit(ev.pop("k"), **ev)
            if pv["bad"] and self.autoban:
                self.leeches.append((h, k))
            if t - (m.get("ping_t") or 0) > 60:
                self._queue_ping(pv["ip"], pv["port"], "I" in pv["fl"], h, k)
        self.pending = keep

    def conn_record(self, pv):
        return {"ip": pv.get("ip"), "port": pv.get("port"), "city": pv.get("city"), "region": pv.get("rg"),
                "country": pv.get("co"), "cc": pv.get("cc"), "client": pv.get("cl"), "isp": pv.get("isp"),
                "host": pv.get("host"), "dist": pv.get("dist"), "lat": pv.get("lat"), "lon": pv.get("lon")}

    # -- enrichment
    def _schedule_pings(self):
        t = now()
        n = 0
        for (h, k), c in list(self.conns.items()):
            if n >= 3:
                break
            m = self.ipmeta.get(c["ip"])
            if m and t - m["ping_t"] > 60 and c["ip"] not in self.ping_inflight:
                p = (self.tabs.get(h) or {}).get("peers", {}).get(k) or {}
                if self._queue_ping(c["ip"], p.get("port"), "I" in (p.get("flags") or ""), h, k):
                    n += 1

    def _queue_ping(self, ip, port, incoming, h, k):
        if self.args.no_ping or ip in self.ping_inflight or len(self.ping_inflight) > 40:
            return False
        if not self.demo and not is_public(ip):
            return False
        m = self.ipmeta.get(ip)
        if m is None:
            return False
        m["ping_t"] = now()
        self.ping_inflight.add(ip)
        self.ping_pool.submit(self._do_ping, ip, port, incoming, h, k)
        return True

    def _do_ping(self, ip, port, incoming, h, k):
        try:
            r = self.src.ping(ip, port, incoming, self.home) if self.demo else self.pinger.ping(ip, port, incoming)
        except Exception:
            r = {"rtt": None, "ttl": None, "method": "error"}
        with self.lock:
            self.ping_inflight.discard(ip)
            m = self.ipmeta.get(ip)
            if m is None:
                return
            r["t"] = now()
            m["ping"] = r
            m["pings"].append((round(r["t"]), r["rtt"]))
            self.stats["pings"] += 1
            self.stats["ping_" + r["method"]] += 1
            dist = self._dist(m.get("geo") or {})
            self.emit("ping", ip=ip, rtt=r["rtt"], ttl=r["ttl"], method=r["method"], dist=dist,
                      climit=round(dist / 100, 1) if dist is not None else None, key=k, h=h)
            p = (self.tabs.get(h) or {}).get("peers", {}).get(k)
            if p:
                conn = self.conn_record(self._peer_view(h, k, p, now()))
                for ev in self.ach.on_ping(r["rtt"], dist, conn, self.torrent_name(h)):
                    self.emit(ev.pop("k"), **ev)

    def _do_rdns(self, ip):
        try:
            host = self.src.rdns(ip) if self.demo else (rdns_lookup(ip) if is_public(ip) else None)
        except Exception:
            host = None
        with self.lock:
            self.rdns_inflight.discard(ip)
            m = self.ipmeta.get(ip)
            if m is None:
                return
            m["host"], m["host_done"] = host, True
            self.stats["rdns_ok" if host else "rdns_fail"] += 1
            if host:
                self.emit("rdns", ip=ip, host=host)

    def geo_worker(self):
        down = False
        while True:
            time.sleep(0.5)
            with self.lock:
                batch = list(self.geo_q.keys())[:100]
            if not batch:
                continue
            try:
                res = self.src.geo_lookup(batch) if self.demo else self.geo_api.lookup(batch)
            except Exception as e:
                if not down:
                    self.emit("sys", msg="geo lookup failed (%s); trying again every 30 s" % e.__class__.__name__)
                down = True
                time.sleep(30)
                continue
            if down:
                down = False
                self.emit("sys", msg="geo lookups work again")
            t = now()
            with self.lock:
                self.stats["geo_batches"] += 1
                for ip in batch:
                    self.geo_q.pop(ip, None)
                    g = res.get(ip) or {"status": "fail"}
                    g["_t"] = t
                    ok = g.get("status") == "success"
                    self.stats["geo_ok" if ok else "geo_fail"] += 1
                    if ok:
                        self.geo_cache[ip] = g
                        self.geo_new += 1
                    m = self.ipmeta.get(ip)
                    if m is not None:
                        m["geo"] = g
            if not self.demo:
                time.sleep(4.2)  # stay under ip-api's 15 batches per minute

    def own_changed(self):
        """The network changed: forget the public IP until it has been checked again."""
        self.own_t, self.own_bad, self.own_fail, self.own_gen = 0, 0, 0, self.own_gen + 1
        self.own_next = now() + 1

    def own_fresh(self):
        """The public IP, but only if it's recent. An old answer is worse than none: from before the VPN connected, it would
        say you're exposed when you aren't, or the other way around."""
        return self.own if self.own and now() - self.own_t < (90 if self.ks.armed else 700) else None

    def own_kind(self):
        """vpn or home: whose address the last known public IP is."""
        o = self.own
        if not o:
            return None
        a = next((a for a in self.ks.adapters if o.get("_via") and o["_via"] in a.get("ips", ())), None)
        return "vpn" if o.get("proxy") or o.get("hosting") or (a and self.ks.is_vpn(a)) else "home"

    def _refresh_own(self):
        gen, o = self.own_gen, None
        try:
            o = self.src.own() if self.demo else (self.geo_api.own() if self.geo_enabled else None)
        except Exception:
            pass
        with self.lock:
            self.own_busy = False
            if gen != self.own_gen:      # the network changed while asking: this answer may be about the old one
                self.own_next = now()
                return
            if not o or o.get("status") == "fail":
                self.own_fail += 1
                self.own_next = min(self.own_next, now() + min(60, 10 * self.own_fail))
                return
            prev = self.own
            if o.get("_plain") and prev and prev.get("query") == o.get("query"):
                o = dict(prev, _via=o.get("_via"))      # same address as before: we still know whose it is
            self.own, self.own_t, self.own_fail = o, now(), 0
            prot = self.own_kind() == "vpn"
            self.own_bad = 0 if prot else self.own_bad + 1
            if self.own_bad == 1:      # right after connecting, the first answer can still be the old address
                self.own_next = min(self.own_next, now() + 4)
            if not prev or prev.get("query") != o.get("query"):
                out = not prot and any(a["up"] and self.ks.is_vpn(a) for a in self.ks.adapters)
                self.ip_hist.appendleft({"t": now(), "ip": mask_ip(o.get("query")), "isp": o.get("isp"),
                                         "cc": o.get("countryCode"), "city": o.get("city"), "prot": prot, "out": out})
                self.emit("sys", msg="public IP %s · %s · %s" % (
                    mask_ip(o.get("query")), o.get("isp") or "unknown network",
                    "VPN address" if prot else "this app goes around the VPN: see Security for your torrents" if out else
                    "home network: without a VPN, peers see this address"))
            if self.home is None and o.get("lat") is not None:
                self.home = {"lat": o["lat"], "lon": o["lon"], "city": o.get("city"), "auto": True,
                             "name": ("%s %s" % (o.get("city") or "", o.get("region") or "")).strip()}

    # -- views
    def _dist(self, g):
        if self.home and g and g.get("lat") is not None:
            return round(haversine(self.home["lat"], self.home["lon"], g["lat"], g["lon"]), 1)
        return None

    def _peer_view(self, h, k, p, t):
        ip = p.get("ip") or k.rsplit(":", 1)[0].strip("[]")
        m = self.ipmeta.get(ip) or {}
        g = m.get("geo") or {}
        flags = (p.get("flags") or "").replace(" ", "")
        cc = (p.get("country_code") or g.get("countryCode") or "").upper()
        geo_ok = g.get("status") == "success"
        lat, lon = (g.get("lat"), g.get("lon")) if geo_ok else (None, None)
        approx = False
        if lat is None and cc in COUNTRIES:
            hh = int(ip_hash(ip), 16)
            lat = COUNTRIES[cc]["ly"] + ((hh % 1000) / 1000 - 0.5) * 2
            lon = COUNTRIES[cc]["lx"] + (((hh >> 10) % 1000) / 1000 - 0.5) * 3
            approx = True
        dist = brg = None
        if self.home and lat is not None:
            dist = round(haversine(self.home["lat"], self.home["lon"], lat, lon), 1)
            brg = round(bearing(self.home["lat"], self.home["lon"], lat, lon), 1)
        c = self.conns.get((h, k)) or {}
        pg = m.get("ping") or {}
        cl = p.get("client") or ""
        bad = None
        low = (cl + " " + (p.get("peer_id_client") or "")).lower()
        if any(mark in low for mark in BAD_CLIENT_MARKS):
            bad = "known leech / offline-downloader client"
        if p.get("shadowbanned"):
            bad = "shadowbanned by qBittorrent"
        conn = p.get("connection") or ""
        return {
            "h": h, "k": k, "ip": ip, "port": p.get("port"), "cl": cl, "cc": cc,
            "co": p.get("country") or g.get("country") or COUNTRIES.get(cc, {}).get("n"),
            "city": g.get("city") if geo_ok else None,
            # short codes read well ("QC", "CA"); numeric ones ("25") don't, so use the full name for those
            "rg": ((g.get("region") if str(g.get("region") or "").isalpha() else g.get("regionName")) or None)
            if geo_ok else None,
            "lat": lat, "lon": lon, "approx": approx, "geo_ok": geo_ok,
            "isp": g.get("isp"), "asn": g.get("as"), "host": m.get("host"),
            "mob": bool(g.get("mobile")), "prx": bool(g.get("proxy")), "dc": bool(g.get("hosting")) and not g.get("proxy"),
            "tzo": g.get("offset"), "dl": p.get("dl_speed") or 0, "ul": p.get("up_speed") or 0,
            "tdl": p.get("downloaded") or 0, "tul": p.get("uploaded") or 0, "pg": p.get("progress") or 0,
            "fl": flags, "enc": enc_level(flags), "utp": "P" in flags or "tp" in conn.lower(),
            "src": peer_source(flags), "ping": pg.get("rtt"), "ttl": pg.get("ttl"), "pm": pg.get("method"),
            "dist": dist, "brg": brg, "age": round(t - c.get("t0", t)), "bad": bad,
            "os": os_fingerprint(pg.get("ttl"), cl, "", bool(g.get("mobile")),
                                 bool(g.get("hosting")) and not g.get("proxy"))[0] if pg.get("ttl") else None,
            "pid": p.get("peer_id_client"),
            "ts": ((self.plus.sc.get((h, k)) or {}).get("s", 0)) if getattr(self, "plus", None) else 0,
        }

    def peer_views(self, sel):
        t = now()
        hs = list(self.tabs) if sel == "all" else [sel]
        return [self._peer_view(h, k, p, t) for h in hs for k, p in (self.tabs.get(h) or {}).get("peers", {}).items()]

    def peer_detail(self, h, k):
        with self.lock:
            p = (self.tabs.get(h) or {}).get("peers", {}).get(k)
            if p is None:
                return None
            t = now()
            pv = self._peer_view(h, k, p, t)
            m = self.ipmeta.get(pv["ip"]) or {}
            c = self.conns.get((h, k)) or {}
            g = {kk: vv for kk, vv in (m.get("geo") or {}).items() if not kk.startswith("_")}
            tor = self.torrents.get(h) or {}
            size = tor.get("size") or tor.get("total_size") or 0
            prog = list(c.get("prog") or [])
            est = None
            if len(prog) >= 2 and prog[-1][0] > prog[0][0] and size:
                rate = (prog[-1][1] - prog[0][1]) * size / (prog[-1][0] - prog[0][0])
                if rate > 0:
                    est = {"rate": rate, "eta": (1 - prog[-1][1]) * size / rate, "window": prog[-1][0] - prog[0][0]}
            init, hops = os_guess(pv.get("ttl"))
            osn, osc, osr = os_fingerprint(pv.get("ttl"), pv.get("cl"), p.get("peer_id_client"), pv.get("mob"), pv.get("dc"))
            lt = None
            if g.get("offset") is not None:
                lt = datetime.fromtimestamp(t + g["offset"], timezone.utc).strftime("%H:%M")
            others = [self.torrent_name(x) for x in (m.get("torrents") or ()) if x != h and x in self.torrents]
            pg = m.get("ping") or {}
            return {
                "peer": pv, "raw": dict(p), "geo": g, "host_done": m.get("host_done"),
                "flags": [{"f": f, "d": FLAG_INFO.get(f, "")} for f in pv["fl"]],
                "pid": decode_peer_id(p.get("peer_id_client")), "os": osn, "os_conf": osc, "os_why": osr,
                "ttl0": init, "hops": hops,
                "climit": round(pv["dist"] / 100, 1) if pv.get("dist") is not None else None,
                "eff": round(pv["dist"] / 100 / pg["rtt"] * 100, 1) if pg.get("rtt") and pv.get("dist") else None,
                "local_time": lt, "first_seen": m.get("first"), "connected_since": c.get("t0"),
                "reconnects": reconnects(m), "peak_dl": c.get("peak_dl"), "peak_ul": c.get("peak_ul"),
                "hist": list(c.get("hist") or [])[-120:], "pings": list(m.get("pings") or []), "ping": pg,
                "est": est, "torrent": tor.get("name"), "torrent_size": size, "other_torrents": others,
                "home": self.home, "ip_version": 6 if ":" in pv["ip"] else 4,
                "default_port": 6881 <= (pv.get("port") or 0) <= 6889,
                "threat": self.plus.score(pv), "profile": self.plus.profile(pv["ip"]),
                "banned": pv["ip"] in self.plus.banlist,
            }

    def secops(self, peers):
        n = len(peers)
        enc_full = sum(1 for p in peers if p["enc"] == 2)
        enc_hs = sum(1 for p in peers if p["enc"] == 1)
        o, sh = self.own or {}, self.ks.shield
        prot = sh["state"] == "vpn" and self.ks.vpn_ok is not False
        pr = self.prefs or {}
        flagged = sum(1 for p in peers if p["bad"])
        aud = self.audit(peers, prot, flagged, n - enc_full - enc_hs)
        score, grade = aud["score"], aud["grade"]
        nets = collections.Counter("%s %s" % ((p.get("isp") or "?"), p.get("cc") or "") for p in peers if p.get("isp"))
        return {
            "n": n, "enc_full": enc_full, "enc_hs": enc_hs, "plain": n - enc_full - enc_hs,
            "inbound": sum(1 for p in peers if "I" in p["fl"]), "outbound": sum(1 for p in peers if "I" not in p["fl"]),
            "utp": sum(1 for p in peers if p["utp"]), "ipv6": sum(1 for p in peers if ":" in p["ip"]),
            "vpn": sum(1 for p in peers if p["prx"]), "dc": sum(1 for p in peers if p["dc"]),
            "mobile": sum(1 for p in peers if p["mob"]), "flagged": flagged,
            "countries": len({p["cc"] for p in peers if p["cc"]}), "networks": len({p["asn"] for p in peers if p["asn"]}),
            "biggest": nets.most_common(1)[0][0] if nets else None,
            "score": score, "grade": grade, "protected": prot, "since": self.shield_since,
            "known": sh["state"] != "unknown" or self.ks.vpn_ok is False, "shield": sh,
            "own_kind": self.own_kind(), "own_fresh": bool(self.own_fresh()), "own_t": self.own_t or None,
            "bind_to": None if self.ks.bound() else next((a["name"] for a in self.ks.adapters if a["up"] and self.ks.is_vpn(a)), None),
            "own_ip": mask_ip(o.get("query")), "own_isp": o.get("isp"), "own_org": o.get("org"),
            "iface": pr.get("current_interface_name") or pr.get("current_network_interface") or "",
            "enc_pref": pr.get("encryption"), "anon": pr.get("anonymous_mode"), "upnp": pr.get("upnp"),
            "audit": aud, "ks": {"armed": self.ks.armed, "tripped": self.ks.tripped, "vpn_ok": self.ks.vpn_ok},
        }

    def audit(self, peers, prot, flagged, plain):
        pr = self.prefs or {}
        sh = self.ks.shield
        out = []

        def add(cid, title, status, detail, fix=None, w=10, where=None):
            out.append({"id": cid, "title": title, "status": status, "detail": detail, "fix": fix, "w": w, "where": where})

        n = len(peers)
        note = (" This app's own traffic goes around the VPN (split tunneling in your VPN app?), so the public IP on this page is "
                "the app's, not the one your peers see.") if sh["outside"] else ""
        say = sentence(sh["why"]) + "."
        if self.ks.vpn_ok is False and sh["state"] not in ("leak", "home"):
            add("vpn", "VPN", "fail", self.ks.why + ".", "Connect your VPN before you torrent, then arm the kill switch.", 25)
        elif prot:
            add("vpn", "VPN", "pass", say + " Peers see the VPN's address, not your home connection." + note, w=25)
        elif sh["state"] == "leak":
            add("vpn", "VPN", "fail", say + " Those peers can see your home address, even though the VPN is on." + note,
                "Lock qBittorrent to the VPN. Then check split tunneling in your VPN app: qBittorrent must not be excluded.", 25)
        elif sh["state"] == "home":
            add("vpn", "VPN", "fail", say + " Every peer you connect to can see it.",
                "Connect your VPN before you torrent, then arm the kill switch.", 25)
        else:
            add("vpn", "VPN", "info", say + note, None, 0)
        iname = pr.get("current_interface_name") or ""
        iid = pr.get("current_network_interface") or ""
        if "current_network_interface" not in pr:
            pass
        elif iid or iname:
            ad = None
            for a in self.ks.adapters:
                if (iname and iname.lower() in (a["name"].lower(), a["desc"].lower())) or \
                        (iid and iid.lower().strip("{}") in (a["guid"].lower().strip("{}"), a["name"].lower())):
                    ad = a
            vpnish = (ad and self.ks.is_vpn(ad)) or any(w in (iname + " " + iid).lower() for w in VPN_WORDS)
            label = iname or (ad and ad["name"]) or iid
            if vpnish:
                add("bind", "qBittorrent bound to the VPN", "pass", "qBittorrent only uses '%s'. If the VPN drops, its "
                    "traffic stops instead of leaking over your real connection. This is the strongest protection "
                    "you have." % label, w=20)
            else:
                add("bind", "qBittorrent bound to the VPN", "warn", "qBittorrent is bound to '%s', which doesn't look like "
                    "a VPN adapter." % label, "qBittorrent → Options → Advanced → Network interface → pick your VPN "
                    "adapter (NordLynx for NordVPN).", 20, "qBittorrent")
        else:
            add("bind", "qBittorrent bound to the VPN", "fail", "qBittorrent can use any network adapter. If the VPN drops, "
                "it carries on over your real connection and your home IP leaks.",
                "qBittorrent → Options → Advanced → Network interface → pick your VPN adapter (NordLynx for NordVPN).",
                20, "qBittorrent")
        ks = self.ks
        if ks.tripped:
            add("ks", "Seed the World kill switch", "fail", "Tripped: %s. %s stopped." % (ks.reason, many(len(ks.stopped), "torrent")),
                "Reconnect the VPN. Seed the World restarts the torrents 15 s after it's healthy" +
                ("." if ks.resume else " (auto-restart is off: start them in qBittorrent)."), 10, "here")
        elif ks.armed:
            add("ks", "Seed the World kill switch", "pass", "Armed. Checking %s every 2 s%s." % (
                "'%s'" % ks.adapter["name"] if ks.adapter else "for a VPN adapter",
                " and where qBittorrent's connections go" if ks.check_ip else ""), w=10)
        else:
            add("ks", "Seed the World kill switch", "warn", "Off. If the VPN drops, nothing stops your torrents.",
                "Arm it in the KILL SWITCH panel.", 10, "here")
        enc = pr.get("encryption")
        if enc == 1:
            add("enc", "Protocol encryption", "pass", "Required: qBittorrent refuses peers that won't encrypt.", w=10)
        elif enc == 0:
            add("enc", "Protocol encryption", "warn", "Preferred, but plaintext is still allowed: %d of %d connected peers "
                "are plaintext. Encryption hides what the traffic is from your ISP; it does not hide your IP from peers."
                % (plain, n), "qBittorrent → Options → BitTorrent → Encryption mode → Require encryption. You'll have "
                "fewer peers.", 10, "qBittorrent")
        elif enc == 2:
            add("enc", "Protocol encryption", "fail", "Disabled: every connection is plaintext.",
                "qBittorrent → Options → BitTorrent → Encryption mode → Require encryption.", 10, "qBittorrent")
        if pr.get("anonymous_mode") is not None:
            if pr["anonymous_mode"]:
                add("anon", "Anonymous mode", "pass", "On: qBittorrent hides its name and version and your listening "
                    "port from peers and trackers.", w=4)
            else:
                add("anon", "Anonymous mode", "info", "Off: peers see your client name, version and port. Turning it on "
                    "breaks some private trackers.", "qBittorrent → Options → BitTorrent → Enable anonymous mode.", 0,
                    "qBittorrent")
        if pr.get("upnp") is not None:
            if pr["upnp"]:
                add("upnp", "UPnP / NAT-PMP", "warn", "On: qBittorrent asks your router to open a port automatically. "
                    "Behind a VPN it does nothing useful, and it opens your real router.",
                    "qBittorrent → Options → Connection → untick 'Use UPnP / NAT-PMP port forwarding'.", 5, "qBittorrent")
            else:
                add("upnp", "UPnP / NAT-PMP", "pass", "Off: your router isn't opened automatically.", w=5)
        lp = pr.get("listen_port")
        if lp:
            if 6881 <= lp <= 6889:
                add("port", "Listening port", "warn", "Port %d is in the classic BitTorrent range that ISPs throttle and "
                    "scanners look for." % lp, "Use a random high port (Options → Connection).", 3, "qBittorrent")
            else:
                add("port", "Listening port", "pass", "Port %d isn't a well-known BitTorrent port." % lp, w=3)
        if pr.get("ip_filter_enabled") is not None:
            add("ipf", "IP filter / blocklist", "pass" if pr["ip_filter_enabled"] else "info",
                "A blocklist is loaded." if pr["ip_filter_enabled"] else "No blocklist. Optional: it blocks known bad "
                "ranges, but public lists are often stale.", None if pr["ip_filter_enabled"] else
                "Options → Connection → IP Filtering.", 2 if pr["ip_filter_enabled"] else 0, "qBittorrent")
        pt = pr.get("proxy_type")
        if pt is not None:
            on = pt not in ("None", "none", "", -1, 0, None)
            add("proxy", "Proxy for peer connections", "pass" if on and pr.get("proxy_peer_connections") else "info",
                ("Peer connections go through a %s proxy." % pt) if on and pr.get("proxy_peer_connections") else
                "No proxy. Fine if you use a VPN; a SOCKS5 proxy is an alternative.", None, 3 if on else 0)
        wa = pr.get("web_ui_address")
        if wa is not None:
            if wa in ("*", "", "0.0.0.0", "::"):
                add("webaddr", "Web UI address", "warn", "The Web UI listens on every network adapter, so anyone on your "
                    "LAN (or VPN subnet) can reach its login page.", "qBittorrent → Options → Web UI → IP address → "
                    "127.0.0.1 (Seed the World only needs localhost).", 8, "qBittorrent")
            else:
                add("webaddr", "Web UI address", "pass", "The Web UI only listens on %s." % wa, w=8)
        if pr.get("web_ui_upnp") is not None:
            if pr["web_ui_upnp"]:
                add("webupnp", "Web UI port forwarding", "fail", "The Web UI port is forwarded on your router with UPnP: "
                    "it's reachable from the internet.", "Options → Web UI → untick 'Use UPnP / NAT-PMP to forward the "
                    "port from my router'.", 15, "qBittorrent")
            else:
                add("webupnp", "Web UI port forwarding", "pass", "The Web UI isn't forwarded to the internet.", w=15)
        hard = [k for k, lab in (("web_ui_csrf_protection_enabled", "CSRF"), ("web_ui_clickjacking_protection_enabled",
                "clickjacking"), ("web_ui_host_header_validation_enabled", "host header")) if pr.get(k) is False]
        if any(k in pr for k in ("web_ui_csrf_protection_enabled", "web_ui_clickjacking_protection_enabled")):
            if hard:
                add("webhard", "Web UI hardening", "fail", "These protections are off: %s." % ", ".join(
                    h.replace("web_ui_", "").replace("_enabled", "").replace("_", " ") for h in hard),
                    "Options → Web UI → Security → tick all three protections.", 8, "qBittorrent")
            else:
                add("webhard", "Web UI hardening", "pass", "CSRF, clickjacking and host-header protection are on.", w=8)
        if pr.get("bypass_auth_subnet_whitelist_enabled"):
            add("webauth", "Web UI password", "warn", "Devices in %s can control qBittorrent without a password." %
                (pr.get("bypass_auth_subnet_whitelist") or "a whitelisted subnet"),
                "Options → Web UI → untick 'Bypass authentication for clients in whitelisted IP subnets'.", 6,
                "qBittorrent")
        elif pr.get("bypass_local_auth") is not None:
            add("webauth", "Web UI password", "info" if pr["bypass_local_auth"] else "pass",
                "Programs on this PC can use the Web UI without a password (that's how Seed the World connects without "
                "one)." if pr["bypass_local_auth"] else "Every Web UI client needs the password.",
                "Untick 'Bypass authentication for clients on localhost' and start Seed the World with --user / --password."
                if pr["bypass_local_auth"] else None, 0 if pr["bypass_local_auth"] else 4, "qBittorrent")
        if pr.get("use_https") is not None and wa not in (None, "127.0.0.1", "localhost", "::1"):
            add("https", "Web UI HTTPS", "pass" if pr["use_https"] else "warn",
                "On." if pr["use_https"] else "The Web UI is reachable from other devices without HTTPS, so its "
                "password crosses the network in plain text.", None if pr["use_https"] else
                "Bind it to 127.0.0.1, or turn on HTTPS in Options → Web UI.", 4, "qBittorrent")
        if pr.get("dht") is not None:
            on = [x for x in ("dht", "pex", "lsd") if pr.get(x)]
            add("disc", "DHT / PeX / LSD", "info", ("On: %s. " % ", ".join(x.upper() for x in on) if on else "All off. ") +
                "They find peers without trackers, which public torrents need, and also announce you to more of the "
                "swarm. Private torrents turn them off on their own.", None, 0)
        if n:
            add("flagged", "Leech clients connected", "warn" if flagged else "pass",
                ("%s with an offline-downloader or leech client (Xunlei, QQ, Baidu…), which take and rarely give back."
                 % many(flagged, "connected peer")) if flagged else "None connected right now.",
                "Ban them in the THREATS panel, or turn on auto-ban." if flagged else None, 4, "here")
        wsum = sum(c["w"] for c in out if c["status"] != "info")
        got = sum(c["w"] * {"pass": 1, "warn": 0.5}.get(c["status"], 0) for c in out if c["status"] != "info")
        score = round(100 * got / wsum) if wsum else 0
        grade = "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 60 else "D" if score >= 40 else "F"
        cnt = collections.Counter(c["status"] for c in out)
        return {"checks": out, "score": score, "grade": grade, "pass": cnt["pass"], "warn": cnt["warn"],
                "fail": cnt["fail"], "info": cnt["info"]}

    def ban(self, keys, auto=False, reason=None, until=0, src=None):
        """keys: [(hash, peer key)]. Bans those peers in qBittorrent (it drops them and refuses them later). Don't call it
        with the lock held: a slow qBittorrent would freeze the dashboard."""
        t = now()
        recs = []
        with self.lock:
            for h, k in keys:
                p = (self.tabs.get(h) or {}).get("peers", {}).get(k)
                ip, _, port = k.rpartition(":")
                if p is None and not auto and port.isdigit() and ip.strip("[]") in self.ipmeta:
                    p = {"port": int(port)}      # it left between the look and the click: ban it all the same, it may be back in a minute
                if p is not None:
                    recs.append((k, self._peer_view(h, k, p, t)))
        if not recs:
            return 0
        try:
            self.src.ban([k for k, _ in recs])
        except QbError as e:
            self.emit("err", msg="ban failed: %s" % e)
            return 0
        with self.lock:
            for k, pv in recs:
                why = reason or pv["bad"] or "banned by you"
                self.plus.on_banned(pv, why, auto, until, src)
                self.bans.appendleft({"t": t, "ip": pv["ip"], "port": pv["port"], "cl": pv["cl"], "cc": pv["cc"],
                                      "city": pv["city"], "isp": pv["isp"], "reason": why, "auto": auto,
                                      "torrent": self.torrent_name(pv["h"])})
                self.emit("ban", ip=pv["ip"], cl=pv["cl"], cc=pv["cc"], city=pv["city"],
                          reason=("auto-ban: " if auto and not reason else "") + why)
        return len(recs)

    def can_give(self, h):
        """Until we have a bit of a torrent ourselves, a peer at 0% has nothing to take: that says nothing about it."""
        return ((self.torrents.get(h) or {}).get("progress") or 0) > 0

    def security(self):
        with self.lock:
            peers = self.peer_views("all")
            sec = self.secops(peers)
            flagged = [p for p in peers if p["bad"]]
            plain_cl = collections.Counter(p["cl"].split(" ")[0] if p["cl"] else "?" for p in peers if not p["enc"])
            enc_cl = collections.Counter(p["cl"].split(" ")[0] if p["cl"] else "?" for p in peers if p["enc"])
            cc_exp = collections.Counter(p["co"] or p["cc"] or "?" for p in peers).most_common(8)
            ipc = collections.Counter((p["h"], p["ip"]) for p in peers)
            idle_s = 60 if self.demo else 300
            watchers = []
            for p in peers:
                if not self.demo and not is_public(p["ip"]):
                    continue      # your own network, like in the rules
                why = []
                sits = not p["tdl"] and not p["tul"] and p["pg"] == 0 and self.can_give(p["h"])
                if sits and p["dc"] and p["age"] >= idle_s:
                    why.append("datacenter IP, has 0%% of the file and hasn't sent or taken a byte in %s" % fmt_dur(p["age"]))
                elif sits and p["age"] >= idle_s * 3:
                    why.append("0%% of the file and no data either way for %s" % fmt_dur(p["age"]))
                if ipc[p["h"], p["ip"]] >= 3:
                    why.append("%d connections from this one IP to one torrent" % ipc[p["h"], p["ip"]])
                m = self.ipmeta.get(p["ip"]) or {}
                rc = reconnects(m)
                if rc >= 6:
                    why.append("reconnected %d times" % rc)
                if why:
                    watchers.append(dict(p, why=why))
            watchers.sort(key=lambda x: (-len(x["why"]), -x["age"]))
            tl = [{"t": x["t"], "k": "ks", "level": x.get("level"), "msg": x["msg"]} for x in list(self.ks.log)]
            tl += [{"t": b["t"], "k": "ban", "level": "alert", "msg": "banned %s (%s) · %s%s" % (
                b["ip"], b.get("cl") or "?", b.get("reason") or "", " · auto" if b.get("auto") else "")} for b in list(self.bans)[:40]]
            tl += [{"t": x["t"], "k": "ip", "level": "ok" if x["prot"] else "info" if x.get("out") else "alert", "msg": "public IP is now %s · %s%s" % (
                x["ip"], x.get("isp") or "?", " (VPN)" if x["prot"] else " (this app only, around the VPN)" if x.get("out") else " (home network)")} for x in self.ip_hist]
            tl.sort(key=lambda x: -x["t"])
            wr = self.plus.watch_rule() or dict(WATCH_RULE, on=False)
            return {"sec": sec, "ks": self.ks.status(), "autoban": self.autoban, "boot_guard": bool(self.plus.cfg.get("boot_guard")),
                    "autoban_w": {"on": bool(wr.get("on")), "dur": wr.get("dur") or 0}, "bans": list(self.bans)[:60],
                    "watchers": watchers[:40], "ip_hist": list(self.ip_hist), "timeline": tl[:60], "idle_s": idle_s,
                    "flagged": flagged, "plain_by_client": plain_cl.most_common(8), "enc_by_client": enc_cl.most_common(8),
                    "exposure": cc_exp, "demo": self.demo, "demo_vpn": getattr(self.src, "vpn_up", None),
                    "geo": self.geo_enabled}

    def bind_vpn(self):
        """Lock qBittorrent to the VPN adapter: then it can't reach a peer any other way."""
        try:
            with self.lock:
                self.ks.adapters = self.src.adapters() if self.demo else list_adapters()
                ups = {a["name"]: a for a in self.ks.adapters if a["up"] and self.ks.is_vpn(a)}
                want = self.ks.adapter["name"] if self.ks.adapter else None
            if not ups:
                return {"error": "No VPN adapter is up. Connect your VPN first."}
            ifs = self.src.call("app/networkInterfaceList") or []
            hit = sorted((i for i in ifs if i.get("name") in ups), key=lambda i: i["name"] != want)
            if not hit:
                return {"error": "qBittorrent doesn't list your VPN adapter. Restart qBittorrent while the VPN is on, then try again."}
            self.src.set_prefs({"current_network_interface": hit[0]["value"], "current_interface_address": ""})
            with self.lock:
                self.prefs = dict(self.prefs or {}, current_network_interface=hit[0]["value"], current_interface_name=hit[0]["name"])
                self.ks.check()
                self.ks._note("ok", "qBittorrent is now locked to %s" % hit[0]["name"])
            return {"ok": True, "name": hit[0]["name"]}
        except QbError as x:
            return {"error": "qBittorrent didn't accept it: %s" % x}

    def flagged_keys(self):
        with self.lock:
            return [(p["h"], p["k"]) for p in self.peer_views("all") if p["bad"]]

    def security_action(self, d):
        a = d.get("action")
        if a == "bind_vpn":
            return self.bind_vpn()
        if a == "ban":
            keys = [(str(x[0]), str(x[1])) for x in (d.get("peers") or [])[:500] if isinstance(x, list) and len(x) == 2]
            if d.get("flagged"):
                keys = self.flagged_keys()
            return {"banned": self.ban(keys)}
        if a == "autoban":
            self.autoban = bool(d.get("on"))
            self.emit("sys", msg="auto-ban of leech clients " + ("ON" if self.autoban else "off"))
            self.save_cfg()
            if self.autoban:
                self.ban(self.flagged_keys(), auto=True)
            return {"ok": True}
        if a == "autoban_watch":
            self.plus.set_watch_rule(bool(d.get("on")))
            return {"ok": True}
        with self.lock:
            if a == "ks":
                self.ks.set(d)
                self.ks.check()
            elif a == "simulate" and self.demo:
                self.src.vpn_up = bool(d.get("vpn_up"))
                self.emit("sys", msg="demo: VPN " + ("reconnected" if self.src.vpn_up else "dropped (simulated)"))
                self.ks.check()
                threading.Thread(target=self._refresh_own, daemon=True).start()
            else:
                return {"error": "unknown action"}
        return {"ok": True}

    def state(self, sel, since):
        with self.lock:
            if sel and (sel == "all" or sel in self.torrents):
                self.selected = sel
            sel = self.selected
            peers = self.peer_views(sel)
            tl = []
            for h, t in self.torrents.items():
                tl.append({"h": h, "name": t.get("name"), "pg": t.get("progress", 0), "dl": t.get("dlspeed", 0),
                           "ul": t.get("upspeed", 0), "size": t.get("size") or t.get("total_size") or 0,
                           "state": t.get("state"), "peers": len((self.tabs.get(h) or {}).get("peers", {})),
                           "seeds": t.get("num_seeds", 0), "leechs": t.get("num_leechs", 0),
                           "swarm_seeds": t.get("num_complete", 0), "swarm_peers": t.get("num_incomplete", 0),
                           "eta": t.get("eta"), "ratio": t.get("ratio"), "avail": t.get("availability")})
            tl.sort(key=lambda x: (-(x["dl"] + x["ul"]), (x["name"] or "").lower()))
            pieces = None
            if self.pieces and self.pieces[0] == sel and self.pieces[1]:
                st = self.pieces[1]
                n = len(st)
                nb = min(n, 900)
                buckets = []
                for b in range(nb):
                    a = b * n // nb
                    seg = st[a:max(a + 1, (b + 1) * n // nb)]
                    buckets.append([round(sum(1 for s in seg if s == 2) / len(seg), 2), 1 if 1 in seg else 0])
                pieces = {"total": n, "have": sum(1 for s in st if s == 2), "dl": sum(1 for s in st if s == 1),
                          "b": buckets, "psize": self.props.get("piece_size")}
            ev = [e for e in self.events if e["s"] > since][-400:] if since >= 0 else list(self.events)[-300:]
            ss = self.server
            return {
                "ok": self.error is None, "error": self.error, "demo": self.demo, "version": VERSION, "boot": self.started,
                "qb": self.qb_version, "sel": sel, "torrents": tl, "peers": peers, "pieces": pieces,
                "transfer": {"dl": ss.get("dl_info_speed", 0), "ul": ss.get("up_info_speed", 0),
                             "dht": ss.get("dht_nodes", 0), "status": ss.get("connection_status"),
                             "sdl": ss.get("dl_info_data", 0), "sul": ss.get("up_info_data", 0),
                             "conns": ss.get("total_peer_connections")},
                "home": self.home, "sec": self.secops(peers), "events": ev, "seq": self.seq,
                "ach": self.ach.summary(), "hist": [[x[1], x[2]] for x in list(self.hist)[-180:]],
                "geo_pending": len(self.geo_q), "globe": self.globe_view(), "pod": self.places.today_brief(),
                "ks": {"armed": self.ks.armed, "tripped": self.ks.tripped, "vpn_ok": self.ks.vpn_ok,
                       "adapter": (self.ks.adapter or {}).get("name")},
                "upd": self.upd.view(),
            }

    def nerds(self):
        with self.lock:
            sel = self.selected
            peers = self.peer_views(sel)
            t = now()
            lat = sorted(getattr(self.src, "lat", None) or [])

            def pct(a, q):
                return round(a[min(len(a) - 1, int(len(a) * q))], 1) if a else None
            pings = sorted(p["ping"] for p in peers if p["ping"] is not None)
            dists = sorted(p["dist"] for p in peers if p["dist"] is not None)
            dls = sorted((p["dl"] for p in peers), reverse=True)
            gini = 0.0
            if len(dls) > 1 and sum(dls) > 0:
                xs = sorted(dls)
                gini = sum((2 * (i + 1) - len(xs) - 1) * x for i, x in enumerate(xs)) / (len(xs) * sum(xs))
            c5 = [x for x in self.churn if t - x[0] < 300]
            durs = sorted(self.durations)
            dbin = collections.Counter()
            for d in dists:
                dbin["<500" if d < 500 else "500–2k" if d < 2000 else "2k–5k" if d < 5000 else "5k–10k" if d < 10000
                     else ">10k"] += 1
            eff = [p["dist"] / 100 / p["ping"] for p in peers if p["ping"] and p["dist"]]
            ss = dict(self.server)
            tr = []
            for x in self.trackers or []:
                u = x.get("url") or ""
                if "://" in u:
                    u = (url_host(u) or u.split("://")[0] + "://?") + "/…"
                tr.append({"url": u, "status": x.get("status"), "peers": x.get("num_peers"), "seeds": x.get("num_seeds"),
                           "leeches": x.get("num_leeches"), "msg": x.get("msg")})
            props = {k: v for k, v in (self.props or {}).items() if k in (
                "piece_size", "pieces_num", "pieces_have", "total_wasted", "creation_date", "created_by", "addition_date",
                "seeding_time", "time_elapsed", "nb_connections", "nb_connections_limit", "peers_total", "seeds_total",
                "share_ratio", "reannounce", "is_private", "comment")}
            st = self.stats
            return {
                "engine": {"uptime": round(t - self.started), "ticks": self.ticks,
                           "tick_ms": round(sum(self.tick_ms) / len(self.tick_ms), 1) if self.tick_ms else None,
                           "api_calls": getattr(self.src, "calls", None), "api_bytes": getattr(self.src, "bytes", None),
                           "api_p50": pct(lat, 0.5), "api_p95": pct(lat, 0.95), "md_rid": self.md_rid,
                           "tracked_torrents": len(self.tabs), "events": st["events"], "ipmeta": len(self.ipmeta),
                           "geo_cache": len(self.geo_cache), "geo_queue": len(self.geo_q), "geo_ok": st["geo_ok"],
                           "geo_fail": st["geo_fail"], "geo_hits": st["geo_cache_hits"], "geo_batches": st["geo_batches"],
                           "geo_remaining": getattr(self.geo_api, "remaining", None), "rdns_ok": st["rdns_ok"],
                           "rdns_fail": st["rdns_fail"], "pings": st["pings"], "ping_icmp": st["ping_icmp"],
                           "ping_tcp": st["ping_tcp"], "ping_timeout": st["ping_timeout"],
                           "connects": st["connects"], "disconnects": st["disconnects"],
                           "geo_source": "simulated" if self.demo else ("off" if not self.geo_enabled else "ip-api.com")},
                "qb": dict({"version": self.qb_version, "api": self.api_version}, **{k: ss.get(k) for k in (
                    "connection_status", "dht_nodes", "total_peer_connections", "alltime_dl", "alltime_ul", "global_ratio",
                    "dl_info_data", "up_info_data", "total_wasted_session", "queued_io_jobs", "read_cache_hits",
                    "read_cache_overload", "write_cache_overload", "average_time_queue", "total_buffers_size",
                    "total_queued_size", "free_space_on_disk", "dl_rate_limit", "up_rate_limit", "use_alt_speed_limits")}),
                "prefs": {k: self.prefs.get(k) for k in ("encryption", "anonymous_mode", "upnp", "dht", "pex", "lsd",
                                                         "listen_port", "current_network_interface", "max_connec",
                                                         "max_connec_per_torrent")},
                "swarm": {"n": len(peers), "tcp": sum(1 for p in peers if not p["utp"]),
                          "utp": sum(1 for p in peers if p["utp"]), "v4": sum(1 for p in peers if ":" not in p["ip"]),
                          "v6": sum(1 for p in peers if ":" in p["ip"]), "inc": sum(1 for p in peers if "I" in p["fl"]),
                          "src": dict(collections.Counter(p["src"] for p in peers)),
                          "states": dict(collections.Counter(f for p in peers for f in p["fl"] if f in "DdUuKO?S")),
                          "seeds": sum(1 for p in peers if p["pg"] >= 1),
                          "avg_pg": round(sum(p["pg"] for p in peers) / len(peers), 3) if peers else None,
                          "top10": round(sum(dls[:10]) / (sum(dls) or 1), 3) if peers else None, "gini": round(gini, 3),
                          "ping_min": pings[0] if pings else None, "ping_p50": pct(pings, 0.5),
                          "ping_p95": pct(pings, 0.95), "pings": pings, "dist_p50": pct(dists, 0.5),
                          "dist_max": dists[-1] if dists else None, "dist_bins": dict(dbin),
                          "eff": round(sum(eff) / len(eff) * 100, 1) if eff else None,
                          "os": collections.Counter(p["os"] for p in peers if p["os"]).most_common(),
                          "os_none": sum(1 for p in peers if not p["ttl"]),
                          "ports": collections.Counter(p["port"] for p in peers).most_common(8),
                          "bt_ports": sum(1 for p in peers if 6881 <= (p["port"] or 0) <= 6889),
                          "asn": collections.Counter(p["asn"] for p in peers if p["asn"]).most_common(10),
                          "clients": collections.Counter(p["cl"] for p in peers if p["cl"]).most_common(15),
                          "conn_min": round(sum(1 for x in c5 if x[1] > 0) / 5, 1),
                          "disc_min": round(sum(1 for x in c5 if x[1] < 0) / 5, 1),
                          "sess_p50": pct(durs, 0.5), "sess_p90": pct(durs, 0.9)},
                "torrent": {"props": props, "trackers": tr, "name": self.torrent_name(sel) if sel != "all" else None},
            }


# --------------------------------------------------------------------------- Plus
# Peer Guard (threat scores, rules, ban list, blocklists, crawler list), privacy checks, torrent health,
# automation, history, weekly challenges and phone alerts. Everything runs inside the engine thread.

class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data, encrypt):
    """Windows DPAPI: secrets are encrypted so only this Windows account can read them back."""
    if sys.platform != "win32":
        return None
    try:
        c32, k32 = ctypes.WinDLL("crypt32"), ctypes.WinDLL("kernel32")
        k32.LocalFree.argtypes = [ctypes.c_void_p]
        buf = ctypes.create_string_buffer(data, len(data))
        bi = _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        bo = _BLOB()
        fn = c32.CryptProtectData if encrypt else c32.CryptUnprotectData
        if not fn(ctypes.byref(bi), "SwarmScope" if encrypt else None, None, None, None, 0, ctypes.byref(bo)):
            return None
        out = ctypes.string_at(bo.pbData, bo.cbData)
        k32.LocalFree(ctypes.cast(bo.pbData, ctypes.c_void_p))
        return out
    except Exception:
        return None


def seal(s):
    if not s:
        return ""
    b = _dpapi(s.encode("utf-8"), True)
    return ("dpapi:" + base64.b64encode(b).decode()) if b else ""


def unseal(s):
    try:
        b = _dpapi(base64.b64decode(s[6:]), False) if str(s).startswith("dpapi:") else None
        return b.decode("utf-8") if b else ""
    except ValueError:
        return ""


CLIENT_FAMS = [("qbittorrent", "qb"), ("µtorrent", "ut"), ("μtorrent", "ut"), ("utorrent", "ut"), ("bittorrent", "ut"),
               ("transmission", "tr"), ("deluge", "de"), ("rtorrent", "rt"), ("libtorrent", "lt"), ("vuze", "az"),
               ("azureus", "az"), ("biglybt", "bi"), ("xunlei", "xl"), ("thunder", "xl"), ("bitcomet", "bc"),
               ("tixati", "tix"), ("aria2", "a2"), ("qqdownload", "qd"), ("baidu", "bn")]
PID_FAMS = {"qB": "qb", "UT": "ut", "UM": "ut", "BT": "ut", "UE": "ut", "TR": "tr", "DE": "de", "lt": "rt",
            "LT": "lt", "AZ": "az", "BI": "bi", "XL": "xl", "SD": "xl", "BC": "bc", "QD": "qd", "BN": "bn"}
FAM_NAME = {"qb": "qBittorrent", "ut": "µTorrent/BitTorrent", "tr": "Transmission", "de": "Deluge", "rt": "rTorrent",
            "lt": "libtorrent", "az": "Vuze", "bi": "BiglyBT", "xl": "Xunlei", "bc": "BitComet", "tix": "Tixati",
            "a2": "aria2", "qd": "QQDownload", "bn": "Baidu"}
FAM_COMPAT = {("de", "lt"), ("lt", "de"), ("rt", "lt"), ("lt", "rt"), ("qb", "lt")}


def reconnects(m):
    """How often an address came back. Its first connection to each torrent you share with it isn't a reconnect."""
    return max(0, (m.get("conns") or 0) - max(1, len(m.get("torrents") or ())))


def client_fam(s):
    low = (s or "").lower()
    for kw, fam in CLIENT_FAMS:
        if kw in low:
            return fam
    return None


def pid_fam(pid):
    s = (pid or "").strip()
    if not s:
        return None
    if s.startswith("TIX"):
        return "tix"
    if s.startswith("A2-"):
        return "a2"
    if len(s) >= 8 and s[0] == "-" and s[7] == "-":
        return PID_FAMS.get(s[1:3])
    return client_fam(s)          # some qBittorrent builds send the decoded name instead of the prefix


RULE_FIELDS = {"score": "threat score ≥", "fake": "fake client", "liar": "fake seed", "watcher": "watcher pattern",
               "leech": "leech client", "blocklist": "on a blocklist", "crawler": "on your crawler list",
               "dc": "datacenter network", "vpn": "VPN / proxy", "plain": "plaintext", "idle": "idle minutes ≥",
               "pg": "progress % ≤", "client": "client contains", "isp": "network contains",
               "country": "country is one of", "port": "port is"}
DEFAULT_RULES = [
    {"id": "r1", "name": "High threat score", "on": False, "all": [{"f": "score", "v": 80}], "act": "ban", "dur": DAY},
    {"id": "r2", "name": "Fake clients", "on": False, "all": [{"f": "fake"}], "act": "ban", "dur": 0},
    {"id": "r3", "name": "Fake seeds", "on": False, "all": [{"f": "liar"}], "act": "ban", "dur": 0},
    {"id": "r4", "name": "Idle datacenter watchers", "on": False, "all": [{"f": "watcher"}, {"f": "dc"}], "act": "ban",
     "dur": 7 * DAY},
    {"id": "watchers", "name": "Auto-ban watchers", "on": False, "all": [{"f": "watcher"}], "act": "ban", "dur": 7 * DAY},
]
WATCH_RULE = DEFAULT_RULES[-1]      # also a switch in the Security tab
TRK_BAD = (4, 5, 6)      # not working, tracker error, unreachable (qBittorrent 5.1 reports all three as 4)
PLUS_DEFAULTS = {
    "rules": DEFAULT_RULES, "bl": {"subs": [], "auto_ban": False}, "crawl": {"asns": [], "learn": True},
    "boot_guard": False,
    "seed": {"on": False, "ratio": 2.0, "rare": 5, "min_h": 0},
    "pt": {"on": False, "min_h": 72, "ratio": 1.0, "restart": True},
    "sched": {"on": False, "windows": [{"days": [0, 1, 2, 3, 4], "from": "09:00", "to": "17:00"}]},
    "game": {"on": False, "procs": ["cs2.exe", "VALORANT-Win64-Shipping.exe", "FortniteClient-Win64-Shipping.exe",
                                    "r5apex.exe", "Zoom.exe", "ms-teams.exe"]},
    "disk": {"on": False, "min_gb": 10, "resume": True},
    "move": {"on": False, "rules": [{"ext": "mkv,mp4,avi", "path": ""}, {"ext": "iso,img", "path": ""}]},
    "watch": {"on": False, "path": ""},
    "alerts": {"ntfy": "", "discord": "", "tg_token": "", "tg_chat": "",
               "ev": {"ks": True, "ban": False, "done": True, "ach": False, "leak": True, "threat": True}},
}
SECRET_KEYS = ("ntfy", "discord", "tg_token")
CHALLENGES = [  # id, text ({n}), metric, goal, mode
    ("ul", "Upload {n} this week", "ul", 50 * GiB, "max"),
    ("cc", "Peers from {n} countries this week", "cc", 100, "max"),
    ("bans", "Ban {n} threats this week", "bans", 25, "max"),
    ("peak", "{n} peers connected at once", "peak", 250, "max"),
    ("ping", "Ping a peer in under {n} ms", "ping", 20, "min"),
    ("enc", "{n} encrypted peers this week", "enc", 60, "max"),
    ("done", "Finish {n} downloads this week", "done", 5, "max"),
    ("night", "{n} peers at 2–5 a.m. their time this week", "night", 1000, "max"),
    ("leak", "Pass the leak test {n} times this week", "leak", 5, "max"),
]
CHAL_POINTS = 50


def _merge(base, over):
    out = json.loads(json.dumps(base))
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif not isinstance(out.get(k), (dict, list)) or type(v) is type(out[k]):
            out[k] = v
    return out


def _ip_int(ip):
    if "." in ip and ":" not in ip:      # .dat lists write 001.009.096.105
        ip = re.sub(r"\b0+(?=\d)", "", ip)
    try:
        a = ipaddress.ip_address(ip)
        return a.version, int(a)
    except ValueError:
        return None, None


V4R = re.compile(r"(\d{1,3}(?:\.\d{1,3}){3})\s*-\s*(\d{1,3}(?:\.\d{1,3}){3})(?:\s*,\s*(\d+)\s*(?:,|$))?")


def parse_blocklist(text, cap=3000000):
    """P2P ('name:1.2.3.4-1.2.3.9'), DAT ('001.002.003.004 - 001.002.003.009 , 000 , name'; a level from 128 up means
    allowed), CIDR and single addresses."""
    rng = {4: [], 6: []}
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in "#;/":
            continue
        m = V4R.search(line)
        try:
            if m:
                if m.group(3) and int(m.group(3)) > 127:
                    continue
                va, ia = _ip_int(m.group(1))
                vb, ib = _ip_int(m.group(2))
                if va == 4 and vb == 4 and ia <= ib:
                    rng[4].append((ia, ib))
            else:
                tok = line.split()[0].split(",")[0]
                if "/" in tok:
                    n = ipaddress.ip_network(tok, strict=False)
                    rng[n.version].append((int(n.network_address), int(n.broadcast_address)))
                else:
                    v, i = _ip_int(tok)
                    if v:
                        rng[v].append((i, i))
        except ValueError:
            continue
        if len(rng[4]) + len(rng[6]) >= cap:
            break
    return rng


def flat_feeds(d, pre=""):
    """qBittorrent's RSS feeds as {name: address}. Feeds can sit in folders, and folders in folders."""
    out = {}
    for k, v in (d or {}).items():
        if isinstance(v, str):
            out[pre + k] = v
        elif isinstance(v, dict) and isinstance(v.get("url"), str):
            out[pre + k] = v["url"]
        elif isinstance(v, dict):
            out.update(flat_feeds(v, pre + k + " / "))
    return out


def clean_section(sec, c):
    """One automation's settings with every value of the right kind: half-typed numbers and lists from the page, or from a
    file an older version saved, must not stop the others."""
    c, base = dict(c) if isinstance(c, dict) else {}, PLUS_DEFAULTS[sec]
    for k, d in base.items():
        v = c.get(k, d)
        if isinstance(d, bool):
            c[k] = bool(v)
        elif isinstance(d, (int, float)):
            c[k] = number(v, d)
        elif isinstance(d, str):
            c[k] = v if isinstance(v, str) else d
        elif isinstance(d, list):
            c[k] = v if isinstance(v, list) else json.loads(json.dumps(d))
    text = lambda x: x if isinstance(x, str) else ""
    if sec == "game":
        c["procs"] = [p.strip() for p in c["procs"] if isinstance(p, str) and p.strip()][:60]
    if sec == "move":
        c["rules"] = [{"ext": text(r.get("ext")), "path": text(r.get("path"))} for r in c["rules"] if isinstance(r, dict)][:40]
    if sec == "sched":
        c["windows"] = [{"days": [d for d in (w.get("days") if isinstance(w.get("days"), list) else []) if d in range(7)],
                         "from": text(w.get("from")), "to": text(w.get("to"))} for w in c["windows"] if isinstance(w, dict)][:20]
    return c


SECTIONS = ("seed", "pt", "sched", "game", "disk", "move", "watch")


class Plus:
    def __init__(self, eng):
        self.e = eng
        self.demo = eng.demo
        self.cfg = _merge(PLUS_DEFAULTS, eng.cfg.get("plus"))
        for sec in SECTIONS:
            self.cfg[sec] = clean_section(sec, self.cfg[sec])
        if not self.cfg.get("watch_rule"):      # settings from before 3.1 don't have it yet; once deleted, it stays deleted
            self.cfg["watch_rule"] = True
            if not self.watch_rule():
                self.cfg["rules"].append(json.loads(json.dumps(WATCH_RULE)))
        self.secret = {k: unseal(self.cfg["alerts"].get(k + "_s", "")) for k in SECRET_KEYS}
        self.path = None if self.demo else os.path.join(data_dir(), "plus.json")
        d = load_json(self.path, {}, keep=True) if self.path else {}
        self.banlist = d.get("banlist") or {}
        self.history = d.get("history") or {}
        self.week = d.get("week") or {}
        self.profiles = {} if self.demo else load_json(os.path.join(data_dir(), "peer-profiles.json"), {})
        self.lock = threading.RLock()
        self.sc = {}
        self.timers = collections.defaultdict(float)
        self.ban_dirty = self.cfg_dirty = False
        self.log = collections.deque(maxlen=120)
        self.bl = {4: ([], []), 6: ([], [])}
        self.bl_parts, self.bl_retry, self.bl_lock = {}, {}, threading.Lock()      # by address: ranges; (failures, next try)
        self.bl_hits = collections.Counter()
        self.isp = collections.deque(maxlen=1440)
        self.prev_bytes = {}
        self.trk = {}
        self.leak = None
        self.game_running = []
        self.rss_seen = ({}, {})      # rules, feeds
        # what we changed in qBittorrent and still have to undo, also if the app was closed in between
        self.alt_by_us = True if d.get("alt_by_us") is True else None      # "kept": it was already on, so leave it on
        self.disk_stopped = [h for h in d.get("disk_stopped") or [] if isinstance(h, str)]
        self.hr_t, self.watch_done = {}, {}
        self.completed = []
        self.today_ips = None
        self.today_cc = set()
        self.last_ul = self.last_dl = None
        self.alert_q = collections.deque(maxlen=50)
        self.alert_log = collections.deque(maxlen=30)
        self.dirty = self.new_qb = False
        if self.cfg.get("boot_guard") and not eng.ks.armed:
            eng.ks.armed, eng.ks.armed_since = True, now()
            self.note("boot guard: kill switch armed at startup")
        if self.demo:
            self._demo_seed()
        threading.Thread(target=self._alert_worker, daemon=True, name="alerts").start()
        threading.Thread(target=self._bl_load, daemon=True, name="blocklists").start()

    # ---------------------------------------------------------------- plumbing
    def note(self, msg, kind="sys"):
        self.log.appendleft({"t": now(), "msg": msg})
        self.e.emit(kind, msg=msg)

    def save_cfg(self):
        c = json.loads(json.dumps(self.cfg))
        for k in SECRET_KEYS:
            c["alerts"].pop(k, None)
            c["alerts"][k + "_s"] = seal(self.secret.get(k, "")) if self.secret.get(k) else ""
        self.e.cfg["plus"] = c
        self.e.save_cfg()

    def save(self, light=False, everything=False):
        """light=True: only plus.json (ban list etc.), used right after a ban changes. The peer profiles are megabytes, so
        they're written every 10 minutes and when quitting (everything=True)."""
        if self.demo or not self.path:
            return
        light = light or not (everything or now() - self.timers["profiles"] >= 600)
        with self.lock:
            if not light:
                self.timers["profiles"] = now()
            obj = {"banlist": self.banlist, "history": self.history, "week": self.week, "alt_by_us": self.alt_by_us is True,
                   "disk_stopped": self.disk_stopped}
            prof = None if light else dict(sorted(self.profiles.items(), key=lambda kv: kv[1][1])[-50000:])
        save_json(self.path, obj)
        if prof is not None:
            save_json(os.path.join(data_dir(), "peer-profiles.json"), prof)

    def _demo_seed(self):
        r = random.Random(7)
        for i in range(30, 0, -1):
            day = datetime.fromtimestamp(now() - i * DAY).strftime("%Y-%m-%d")
            self.history[day] = {"ul": int(r.uniform(4, 38) * GiB), "dl": int(r.uniform(1, 22) * GiB),
                                 "peers": r.randint(300, 1800), "cc": r.randint(30, 80), "bans": r.randint(0, 6),
                                 "peak": r.randint(80, 190), "demo": True}
        self.cfg["bl"]["subs"] = [{"url": "demo://swarmscope-sample-list", "name": "Demo blocklist", "on": True}]
        self.cfg["rss_demo"] = True

    # ---------------------------------------------------------------- the main tick (engine thread, outside its lock)
    def tick(self, t):
        e = self.e
        with e.lock:
            peers = e.peer_views("all")
            self._liars()
            if t - self.timers["score"] >= 2:
                self.timers["score"] = t
                self._score_all(peers)
            if t - self.timers["isp"] >= 2:
                self.timers["isp"] = t
                self._isp_tick(peers)
            self._history_tick(peers)
            self._week_tick(peers)
        if t - self.timers["rules"] >= 5:
            self.timers["rules"] = t
            self._run_rules(peers)
        if t - self.timers["expire"] >= 15:
            self.timers["expire"] = t
            self._expire_bans()
        if t - self.timers["trk"] >= 4:
            self.timers["trk"] = t
            self._trk_tick()
        if t - self.timers["auto"] >= (10 if self.demo else 30):
            self.timers["auto"] = t
            for fn in (self._smart_seed, self._hit_and_run, self._sched_game, self._disk_guard):
                try:
                    fn()
                except QbError as x:
                    self.note("automation: %s" % x, "err")
                except Exception:      # one that fails doesn't take the others, or saving, with it
                    traceback.print_exc()
        if t - self.timers["watch"] >= 10:
            self.timers["watch"] = t
            self._watch_folder()
        while self.completed:
            self._auto_move(self.completed.pop(0))
        if t - self.timers["bl"] >= 60:
            self.timers["bl"] = t
            if any(self._bl_due(s) for s in self.cfg["bl"]["subs"]) and not self.bl_lock.locked():
                threading.Thread(target=self._bl_load, daemon=True).start()
        if self.cfg_dirty:
            self.cfg_dirty = False
            self.e._saving(self.save_cfg)
        if self.ban_dirty:
            self.ban_dirty = False
            self.e._saving(lambda: self.save(light=True))
        if t - self.timers["save"] >= 60:
            self.timers["save"] = t
            self.e._saving(self.save)

    # ---------------------------------------------------------------- Peer Guard
    def _liars(self):
        e, t = self.e, now()
        for (h, k), c in e.conns.items():
            p = (e.tabs.get(h) or {}).get("peers", {}).get(k)
            if not p:
                continue
            if (p.get("progress") or 0) < 0.9999:
                c.pop("full", None)
            else:      # one that has just finished still gets its last blocks for a moment: only what comes later counts
                up, full = p.get("uploaded") or 0, c.get("full")
                if not full or t - full[0] < (5 if self.demo else 30):
                    c["full"] = (full[0] if full else t, up)
                elif up > full[1]:
                    c["full"], c["lie"] = (full[0], up), c.get("lie", 0) + 1
            pr = c.get("prog") or ()
            if len(pr) >= 2 and pr[-1][1] < max(x[1] for x in pr) - 0.02:
                c["back"] = True

    def fake_of(self, p):
        a, b = client_fam(p.get("cl")), pid_fam(p.get("pid"))
        if a and b and a != b and (a, b) not in FAM_COMPAT:
            return "says it's %s but its peer ID belongs to %s" % (FAM_NAME.get(a, a), FAM_NAME.get(b, b))
        return None

    def bl_match(self, ip):
        v, i = _ip_int(ip)
        if not v:
            return None
        starts, ends = self.bl[v]
        j = bisect.bisect_right(starts, i) - 1
        if j >= 0 and ends[j][0] >= i:
            return ends[j][1]
        return None

    def _score_all(self, peers):
        e = self.e
        ipc, traded = collections.Counter(), collections.Counter()
        for p in peers:
            ipc[p["h"], p["ip"]] += 1      # per torrent: sharing several torrents with you is nothing odd
            traded[p["ip"]] += (p["tdl"] or 0) + (p["tul"] or 0)
        idle_s = 60 if self.demo else 300
        crawl = set(a.upper() for a in self.cfg["crawl"]["asns"])
        sc = {}
        for p in peers:
            s, why, tags = 0, [], []
            if p["bad"]:
                s += 60; why.append(p["bad"]); tags.append("leech")
            f = self.fake_of(p)
            if f:
                s += 45; why.append("fake client: " + f); tags.append("fake")
            c = e.conns.get((p["h"], p["k"])) or {}
            if c.get("lie", 0) >= 2:
                s += 40; why.append("claims to have 100% but is still downloading from you"); tags.append("liar")
            elif c.get("back"):
                s += 30; why.append("its progress went backwards (it lied about what it has)"); tags.append("liar")
            idle = not p["tdl"] and not p["tul"]
            sits = idle and p["pg"] == 0 and e.can_give(p["h"])
            if sits and p["dc"] and p["age"] >= idle_s:
                s += 35; why.append("datacenter IP with 0%% that hasn't traded a byte in %s" % fmt_dur(p["age"]))
                tags.append("watcher")
            elif sits and p["age"] >= idle_s * 3:
                s += 20; why.append("0%% and no data either way for %s" % fmt_dur(p["age"])); tags.append("watcher")
            if ipc[p["h"], p["ip"]] >= 3:
                s += 15; why.append("%d connections from one IP to one torrent" % ipc[p["h"], p["ip"]])
            m = e.ipmeta.get(p["ip"]) or {}
            rc = reconnects(m)
            if rc >= 6:
                s += 15; why.append("reconnected %d times" % rc)
            bl = self.bl_match(p["ip"])
            if bl:
                s += 50; why.append("on blocklist “%s”" % bl); tags.append("blocklist")
            asn = (p.get("asn") or "").split(" ")[0].upper()
            if asn and asn in crawl:
                s += 30; why.append("its network %s is on your crawler list" % asn); tags.append("crawler")
            pf = self.profiles.get(ip_hash(p["ip"]))
            if pf and len(pf[4]) >= 3 and not traded[p["ip"]] and pf[5] == 0:
                s += 20; why.append("seen in %d of your torrents and never traded data" % len(pf[4]))
            sc[(p["h"], p["k"])] = {"s": min(100, s), "why": why, "tags": tags}
        self.sc = sc

    def score(self, p):
        return self.sc.get((p["h"], p["k"])) or {"s": 0, "why": [], "tags": []}

    def _cond(self, c, p, sc):
        f, v = c.get("f"), c.get("v")
        try:
            if f == "score":
                return sc["s"] >= float(v or 0)
            if f in ("fake", "liar", "watcher", "leech", "blocklist", "crawler"):
                return f in sc["tags"]
            if f == "dc":
                return bool(p["dc"])
            if f == "vpn":
                return bool(p["prx"])
            if f == "plain":
                return not p["enc"]
            if f == "idle":
                return not p["tdl"] and not p["tul"] and p["age"] >= float(v or 0) * 60
            if f == "pg":
                return p["pg"] * 100 <= float(v or 0)
            if f == "client":
                return bool(v) and str(v).lower() in (p.get("cl") or "").lower()
            if f == "isp":
                return bool(v) and str(v).lower() in (p.get("isp") or "").lower()
            if f == "country":
                ccs = {x.strip().upper() for x in str(v or "").replace(" ", ",").split(",") if x.strip()}
                return p.get("cc") in ccs
            if f == "port":
                return int(v or 0) == p.get("port")
        except (TypeError, ValueError):
            return False
        return False

    def watch_rule(self):
        return next((r for r in self.cfg["rules"] if r.get("id") == WATCH_RULE["id"]), None)

    def set_watch_rule(self, on):
        """The Auto-ban watchers switch in the Security tab: the same rule as in the Guard tab."""
        with self.lock:
            r = self.watch_rule()
            if not r:
                r = json.loads(json.dumps(WATCH_RULE))
                self.cfg["rules"] = self.cfg["rules"] + [r]
            r["on"] = on
        self.note("auto-ban of watchers " + ("ON" if on else "off"))
        self.save_cfg()
        self.timers["rules"] = 0      # don't wait for the next round

    def matches(self, rule, peers):
        conds = [c for c in rule.get("all") or [] if c.get("f") in RULE_FIELDS]
        if not conds:
            return []
        out = []
        for p in peers:
            if p["ip"] in self.banlist or (not self.demo and not is_public(p["ip"])):
                continue
            sc = self.score(p)
            if all(self._cond(c, p, sc) for c in conds):
                out.append(p)
        return out

    def _run_rules(self, peers):
        done = set()
        for rule in self.cfg["rules"]:
            if not rule.get("on"):
                continue
            hit = [p for p in self.matches(rule, peers) if p["ip"] not in done][:50]
            if hit and rule.get("act", "ban") == "ban":
                n = self.e.ban([(p["h"], p["k"]) for p in hit], auto=True, reason="rule: " + rule.get("name", "?"),
                               until=(now() + rule["dur"]) if rule.get("dur") else 0, src="rule")
                done.update(p["ip"] for p in hit)
                rule["hits"] = rule.get("hits", 0) + n
                if n:
                    self.note("rule “%s” banned %s" % (rule.get("name", "?"), ", ".join(p["ip"] for p in hit[:3]) +
                                                       (" +%d more" % (len(hit) - 3) if len(hit) > 3 else "")))
                    self.save_cfg()
        if self.cfg["bl"].get("auto_ban"):
            # many lists hold the private ranges too: never your own network
            hit = [p for p in peers if p["ip"] not in self.banlist and p["ip"] not in done and
                   (self.demo or is_public(p["ip"])) and self.bl_match(p["ip"])][:50]
            n = self.e.ban([(p["h"], p["k"]) for p in hit], auto=True, reason="blocklist", src="blocklist") if hit else 0
            if n:
                self.note("blocklist auto-ban: %s" % many(n, "peer"))
        with self.lock:
            self.e.ach._bump("rules_on", sum(1 for r in self.cfg["rules"] if r.get("on")))

    def on_banned(self, pv, reason, auto, until, src):
        """Called by Engine.ban for every peer it bans."""
        sc = self.score(pv)
        with self.lock:
            self.banlist[pv["ip"]] = {"t": now(), "until": until or 0, "reason": reason, "note": "", "cl": pv.get("cl"),
                                      "cc": pv.get("cc"), "city": pv.get("city"), "isp": pv.get("isp"),
                                      "asn": pv.get("asn"), "src": src or ("auto" if auto else "manual"),
                                      "score": sc["s"]}
            self.ban_dirty = True
            day = self._day()
            self.history.setdefault(day, {}).setdefault("bans", 0)
            self.history[day]["bans"] += 1
            self._wk("bans", 1, "add")
            a = self.e.ach
            a._bump("bans_total", a.vals.get("bans_total", 0) + 1)
            if "watcher" in sc["tags"]:
                a._bump("bans_watch", a.vals.get("bans_watch", 0) + 1)
                asn = (pv.get("asn") or "").split(" ")[0].upper()
                # only hosting networks: one odd peer at home must not put its whole internet provider on the list
                if self.cfg["crawl"].get("learn") and pv.get("dc") and asn.startswith("AS") and asn not in self.cfg["crawl"]["asns"]:
                    self.cfg["crawl"]["asns"].append(asn)
                    self.cfg_dirty = True
                    self.log.appendleft({"t": now(), "msg": "crawler list: learned %s from a banned watcher" % asn})
            if "fake" in sc["tags"] or "liar" in sc["tags"]:
                a._bump("fakes", a.vals.get("fakes", 0) + 1)
        if sc["s"] >= 60:
            self.alert("threat", "Threat banned: %s (%s), score %d. %s" % (
                pv["ip"], pv.get("cl") or "?", sc["s"], "; ".join(sc["why"][:2])))

    def find_bans(self, q=""):
        """The ban list, newest first: all of it, or the ones with q in them."""
        q = q.strip().lower()
        return sorted(({"ip": ip, **b} for ip, b in list(self.banlist.items()) if not q or q in " ".join(
            str(x or "") for x in [ip] + [b.get(k) for k in ("reason", "cl", "cc", "isp", "note", "src")]).lower()),
            key=lambda b: -b.get("t", 0))

    def unban(self, ips):
        ips = [ip for ip in ips if _ip_int(ip)[0]]
        if not ips:
            return 0
        self.e.src.unban(ips)
        with self.lock:
            for ip in ips:
                self.banlist.pop(ip, None)
                self.ban_dirty = True
        self.note("unbanned %s" % (ips[0] if len(ips) == 1 else "%d addresses" % len(ips)))
        return len(ips)

    def _expire_bans(self):
        t = now()
        due = [ip for ip, b in list(self.banlist.items()) if b.get("until") and b["until"] <= t]
        if due:
            try:
                self.e.src.unban(due)
                with self.lock:
                    for ip in due:
                        self.banlist.pop(ip, None)
                self.ban_dirty = True
                self.note("temporary ban ended for %s" % many(len(due), "address", "addresses"))
            except QbError as x:
                self.note("couldn't lift expired bans: %s" % x, "err")

    def import_bans(self, text, note=""):
        ips = {}
        for tok in text.replace(",", "\n").split():
            try:
                a = ipaddress.ip_address(tok.strip("[]"))
            except ValueError:
                continue
            if a.is_private and not str(a).startswith(("192.0.2.", "198.51.100.", "203.0.113.", "2001:db8:")) or \
                    a.is_loopback or a.is_link_local or a.is_unspecified or a.is_multicast:
                continue   # never ban your own network (the RFC 5737 / 3849 demo ranges are allowed)
            ips[str(a)] = 1      # written the way qBittorrent writes it: 2001:DB8::1 is 2001:db8::1
        had = sum(1 for ip in ips if ip in self.banlist)
        ips = [ip for ip in ips if ip not in self.banlist]
        ips, over = ips[:5000], len(ips[5000:])
        if not ips:
            return {"n": 0, "had": had, "over": 0}
        self.e.src.ban_ips(ips)
        with self.lock:
            for ip in ips:
                self.banlist.setdefault(ip, {"t": now(), "until": 0, "reason": "imported", "note": note, "src": "import"})
            self.ban_dirty = True
        self.note("imported %s" % many(len(ips), "banned address", "banned addresses"))
        return {"n": len(ips), "had": had, "over": over}

    # ---------------------------------------------------------------- blocklists
    def _bl_due(self, s):
        """Not loaded yet, or a day old. After a failure: a minute later, then 2, 4, 8 … up to every 6 hours."""
        u = s["url"]
        return bool(s.get("on")) and now() >= self.bl_retry.get(u, (0, 0))[1] and (
            u not in self.bl_parts or bool(s.get("err")) or not 0 <= now() - (s.get("t") or 0) <= DAY)

    def _bl_load(self):
        """Fetch the lists that are due and put them all together. One that can't be fetched keeps the ranges it had."""
        with self.bl_lock:
            self._bl_fetch()

    def _bl_fetch(self):
        for s in self.cfg["bl"]["subs"]:
            if not self._bl_due(s):
                continue
            try:
                if s["url"].startswith("demo://"):
                    text = "Demo watchers:203.0.113.200-203.0.113.254\n# demo list\n198.51.100.240/29\n"
                else:
                    req = urllib.request.Request(s["url"], headers={"User-Agent": "SeedTheWorld/" + VERSION})
                    with urllib.request.urlopen(req, timeout=60) as r:
                        raw = r.read(64 * MiB + 1)
                    if len(raw) > 64 * MiB:
                        raise ValueError("bigger than 64 MiB")
                    if raw[:2] == b"\x1f\x8b":
                        raw = gzip.decompress(raw)
                    if raw[:2] == b"PK":
                        raise ValueError("zip files aren't supported: use the plain or .gz version of the list")
                    text = raw.decode("utf-8", "replace")
                rng = parse_blocklist(text)
                if not rng[4] and not rng[6]:
                    raise ValueError("no address ranges in it: is it the address of the list itself?")
                self.bl_parts[s["url"]] = rng
                self.bl_retry.pop(s["url"], None)
                s.update(n=len(rng[4]) + len(rng[6]), t=now(), err=None)
            except Exception as x:
                n = self.bl_retry.get(s["url"], (0, 0))[0]
                self.bl_retry[s["url"]] = (n + 1, now() + min(6 * 3600, 60 * 2 ** min(n, 9)))
                s.update(err=str(x)[:160])
        subs = list(self.cfg["bl"]["subs"])
        self.bl_parts = {u: r for u, r in self.bl_parts.items() if any(s["url"] == u for s in subs)}
        merged = {4: [], 6: []}
        for s in subs:
            name, rng = s.get("name") or urllib.parse.urlsplit(s["url"]).hostname or "list", self.bl_parts.get(s["url"])
            for v in (4, 6) if s.get("on") and rng else ():
                merged[v] += [(a, b, name) for a, b in rng[v]]
        new = {}
        for v in (4, 6):
            lst = sorted(merged[v])
            new[v] = ([a for a, b, n in lst], [(b, n) for a, b, n in lst])
        self.bl = new

    # ---------------------------------------------------------------- privacy
    def leak_test(self):
        e = self.e
        steps = []
        with e.lock:
            e.ks.check()
            sh, o, kind = e.ks.shield, e.own_fresh() or {}, e.own_kind()
        prot = kind == "vpn"
        st = {"vpn": "pass", "leak": "fail", "home": "fail"}.get(sh["state"], "info")
        steps.append(("Where torrents go", st, sentence(sh["why"]) + (
            ". Peers see your home address even though the VPN is on. Lock qBittorrent to your VPN adapter: the yellow button on this page does it." if sh["state"] == "leak" else ".")))
        if not o:
            steps.append(("Public IP", "info", "Not checked: geo lookups are off (--no-geo)." if not e.geo_enabled else
                          "No service answers right now, so it's unknown. Seed the World keeps trying."))
        elif prot:
            steps.append(("Public IP", "pass", "%s (%s) is your VPN's address." % (mask_ip(o.get("query")), o.get("isp") or "unknown network")))
        elif sh["outside"]:
            steps.append(("Public IP", "info", "%s (%s) is what this app's own traffic shows, because it goes around the VPN. Your "
                          "torrents are checked separately, above." % (mask_ip(o.get("query")), o.get("isp") or "unknown network")))
        else:
            steps.append(("Public IP", "fail", "%s belongs to %s, not to a VPN: your real address is what the internet sees." % (
                mask_ip(o.get("query")), o.get("isp") or "an unknown network")))
        pr = e.prefs or {}
        name = pr.get("current_interface_name") or ""
        guid = pr.get("current_network_interface") or ""
        ads = e.src.adapters() if e.demo else list_adapters()
        bound = next((a for a in ads if guid and (a.get("guid") == guid or a.get("name") == guid)), None) or \
            next((a for a in ads if name and a.get("name") == name), None)
        if not guid and not name:
            steps.append(("qBittorrent bound to the VPN", "warn", "qBittorrent uses any network. If the VPN drops, "
                          "it falls back to your real connection. Use LOCK QBITTORRENT TO THE VPN in Security."))
        elif bound and e.ks.is_vpn(bound):
            steps.append(("qBittorrent bound to the VPN", "pass", "Bound to %s, so it can't send traffic outside the "
                          "tunnel." % bound["name"]))
        else:
            steps.append(("qBittorrent bound to the VPN", "warn", "Bound to %s, which doesn't look like a VPN adapter."
                          % (name or guid)))
        ss = e.server
        ext4, ext6 = ss.get("last_external_address_v4"), ss.get("last_external_address_v6")
        if ext4 is None and ext6 is None:
            steps.append(("IP the swarm sees", "info", "Needs qBittorrent 5.0 or newer, which reports the address "
                          "trackers and peers see."))
        elif ext4:
            old = sh["state"] == "vpn" and sh["basis"] in ("bound", "links")
            if o and ext4 == o.get("query") and (prot or not old):
                steps.append(("IP the swarm sees", "pass" if prot else "fail", "Peers see %s, the same address as "
                              "above%s." % (mask_ip(ext4), "" if prot else ": that's your home IP")))
            else:
                g = e.geo_cache.get(ext4) or (e.src.geo_lookup([ext4]).get(ext4) if e.demo else None)
                if g is None and e.geo_api and e.geo_enabled:
                    try:
                        g = e.geo_api.lookup([ext4], patient=False).get(ext4)
                    except Exception:
                        g = None
                vpnish = bool(g and (g.get("proxy") or g.get("hosting")))
                steps.append(("IP the swarm sees", "pass" if vpnish else "warn" if old or not g else "fail",
                              "%s %s (%s)%s." % ("qBittorrent last reported" if old and not vpnish else "Peers see", mask_ip(ext4),
                                                 (g or {}).get("isp") or "unknown network",
                                                 ", a VPN exit" if vpnish else
                                                 ". Its connections go through the VPN now, so this can be from before the VPN "
                                                 "connected. Restart qBittorrent, then test again" if old else
                                                 ": NOT a VPN. Torrent traffic is leaking around the tunnel"
                                                 if g else ": Seed the World can't tell whose network that is")))
        if ext6:
            steps.append(("IPv6", "warn", "Peers can also reach you over IPv6 at %s. Make sure your VPN tunnels IPv6 "
                          "or turn IPv6 off for qBittorrent." % mask_ip(ext6)))
        elif ext4 is not None:
            steps.append(("IPv6", "pass", "No IPv6 address is exposed to the swarm."))
        steps.append(("Kill switch", "pass" if e.ks.armed else "warn", "Armed: torrents stop within ~2 s if the VPN "
                      "drops." if e.ks.armed else "Off: nothing stops your torrents if the VPN drops."))
        ok = sh["state"] == "vpn" and all(s[1] in ("pass", "info") for s in steps)
        self.leak = {"t": now(), "ok": ok, "steps": [{"name": a, "status": b, "detail": c} for a, b, c in steps]}
        if ok:
            with self.e.ach.lock:
                self.e.ach._add("leak_days", self._day())
            self._wk("leak", 1, "add")
        elif any(s[1] == "fail" for s in steps):
            self.alert("leak", "Leak test FAILED: " + "; ".join("%s: %s" % (a, c) for a, b, c in steps if b == "fail"))
        return self.leak

    def port_check(self):
        e = self.e
        st = e.server.get("connection_status")
        pr = e.prefs or {}
        peers = e.peer_views("all")
        inc = sum(1 for p in peers if "I" in p["fl"])
        port = pr.get("listen_port")
        if st == "connected":
            v, msg = "pass", "Connectable: peers can open connections to you on port %s (%d connected to you now)." % (
                port, inc)
            fixes = []
        elif st == "firewalled":
            v, msg = "fail", "Not connectable: incoming connections to port %s are blocked. You only reach peers that " \
                             "are connectable themselves, so you see fewer peers and seed less." % port
            fixes = ["If you use a VPN: turn on port forwarding in the VPN app (not every VPN offers it) and set "
                     "qBittorrent's listening port to the forwarded port.",
                     "Without a VPN: forward TCP+UDP port %s on your router, or turn on UPnP in the router and in "
                     "qBittorrent (Options → Connection)." % port,
                     "Allow qBittorrent through Windows Firewall (Options → Connection has a checkbox for it)."]
        else:
            v, msg, fixes = "warn", "qBittorrent reports no connection (%s)." % (st or "unknown"), [
                "Check that the VPN or network is up and that qBittorrent isn't bound to a missing adapter."]
        return {"status": v, "msg": msg, "fixes": fixes, "port": port, "upnp": pr.get("upnp"), "incoming": inc,
                "qb_status": st}

    def _trk_tick(self):
        e = self.e
        with e.lock:
            for h in [h for h in self.trk if h not in e.torrents]:
                self.trk.pop(h)
            hs = sorted(e.torrents, key=lambda h: (self.trk.get(h) or {}).get("t", 0))
        if not hs:
            return
        h = hs[0]
        if now() - (self.trk.get(h) or {}).get("t", 0) < (60 if self.demo else 600):
            return
        try:
            lst = e.src.trackers_of(h)
        except QbError:
            lst = []
        self.trk[h] = {"t": now(), "list": lst}

    def tracker_audit(self):
        e = self.e
        rows = {}
        for h, d in list(self.trk.items()):
            t = e.torrents.get(h)
            if not t:
                continue
            mine = {}      # host -> does any of its addresses work, for this torrent
            for x in d["list"]:
                u = x.get("url") or ""
                if "://" not in u:
                    continue
                host = url_host(u)
                if not host:
                    continue
                pu = urllib.parse.urlsplit(u)
                q = urllib.parse.parse_qs(pu.query)
                passkey = any(k.lower() in ("passkey", "pk", "authkey", "torrent_pass", "key", "uid") for k in q) or \
                    bool(re.search(r"/[0-9a-fA-F]{24,}/", pu.path))
                r = rows.setdefault(host, {"host": host, "scheme": pu.scheme, "passkey": False, "torrents": 0,
                                           "working": 0, "failing": 0, "private": 0, "msg": ""})
                r["passkey"] = r["passkey"] or passkey
                mine[host] = max(mine.get(host, 0), 2 if x.get("status") == 2 else 1 if x.get("status") in TRK_BAD else 0)
                if x.get("status") in TRK_BAD:
                    r["msg"] = x.get("msg") or r["msg"]
            for host, st in mine.items():
                r = rows[host]
                r["torrents"] += 1
                r["working"] += st == 2
                r["failing"] += st == 1
                r["private"] += bool(t.get("private"))
        out = []
        vpn = self.vpn_on()
        for r in rows.values():
            if r["scheme"] == "https":
                r["risk"], r["why"] = "pass", "Encrypted (HTTPS): only the tracker's name is visible on the way."
            elif r["passkey"] and r["scheme"] == "http":
                r["risk"], r["why"] = "fail", ("Plain HTTP with your private passkey in the address: anyone between %s "
                                               "and the tracker can read and reuse it. Use the tracker's https address "
                                               "if it has one." % ("your VPN's exit" if vpn else "you (ISP, public Wi-Fi)"))
            elif vpn:
                r["risk"], r["why"] = "info", ("Unencrypted (%s), but it travels inside your VPN tunnel, so your ISP "
                                               "can't see it. Your VPN provider could." % r["scheme"].upper())
            else:
                r["risk"], r["why"] = "warn", "Unencrypted (%s): your ISP can see which torrents you announce." % \
                                              r["scheme"].upper()
            out.append(r)
        out.sort(key=lambda r: ({"fail": 0, "warn": 1, "info": 2, "pass": 3}[r["risk"]], -r["torrents"]))
        return {"rows": out, "audited": sum(1 for h in list(self.trk) if h in e.torrents), "torrents": len(e.torrents), "vpn": vpn}

    def vpn_on(self):
        """True when peers see the VPN's address and the kill switch doesn't see a drop."""
        return self.e.ks.shield["state"] == "vpn" and self.e.ks.vpn_ok is not False

    def _isp_tick(self, peers):
        cur = {}
        add = [0, 0, 0]
        for p in peers:
            key = (p["h"], p["k"])
            b = (p["tdl"] or 0) + (p["tul"] or 0)
            cur[key] = b
            d = b - self.prev_bytes.get(key, b)
            if d > 0:
                add[p["enc"]] += d
        self.prev_bytes = cur
        m = int(now() // 60) * 60
        if not self.isp or self.isp[-1][0] != m:
            self.isp.append([m, 0, 0, 0])
        for i in range(3):
            self.isp[-1][i + 1] += add[i]

    # ---------------------------------------------------------------- torrents
    def torrents_report(self):
        e = self.e
        with e.lock:
            ss = e.server
            status = ss.get("connection_status")
            free = ss.get("free_space_on_disk")
            glim = ss.get("dl_rate_limit") or 0
            out = []
            names = collections.defaultdict(list)
            for h, t in e.torrents.items():
                pg = t.get("progress") or 0
                size = t.get("size") or t.get("total_size") or 0
                seeds = t.get("num_complete") or 0
                leech = t.get("num_incomplete") or 0
                avail = t.get("availability")
                st = t.get("state") or ""
                peers = [e._peer_view(h, k, p, now()) for k, p in (e.tabs.get(h) or {}).get("peers", {}).items()]
                complete = pg >= 1
                broken = st in ("error", "missingFiles")
                if broken:
                    grade, gwhy = "?", "Can't grade it: qBittorrent can't use this torrent's files right now."
                elif not complete and avail is not None and 0 <= avail < 1 and seeds == 0:
                    grade, gwhy = "F", "Dead: nobody in the swarm has the whole file."
                elif seeds >= 50:
                    grade, gwhy = "A", "Healthy: %d seeds." % seeds
                elif seeds >= 15:
                    grade, gwhy = "B", "Good: %d seeds." % seeds
                elif seeds >= 5:
                    grade, gwhy = "C", "Thin: only %d seeds." % seeds
                elif seeds >= 1:
                    grade, gwhy = "D", "Fragile: %d seed%s left." % (seeds, "" if seeds == 1 else "s")
                else:
                    grade, gwhy = ("D", "You're the only known copy. Keep seeding.") if complete else (
                        "F", "No seeds reported.")
                last = complete and seeds <= 1 and leech > 0 and not broken
                issues = []
                if st == "missingFiles":
                    issues.append(("fail", "Files missing: they were moved, renamed or deleted, or their drive isn't "
                                           "connected (looked in %s)." % (t.get("save_path") or "?"),
                                   "Reconnect the drive, or right-click it in qBittorrent → Set location → the folder "
                                   "they're in now, then Force recheck. Deleted them on purpose? Remove the torrent."))
                elif st == "error":
                    issues.append(("fail", "qBittorrent reports an error with this torrent.",
                                   "Right-click it in qBittorrent → Force recheck. If that fails, check the disk "
                                   "isn't full or read-only."))
                if not complete and not broken and st not in ("stoppedDL", "pausedDL"):
                    if st == "metaDL":
                        issues.append(("warn", "Still fetching the torrent's info from peers.",
                                       "Needs at least one peer. Check that DHT is on, or add trackers."))
                    if st.startswith("queued"):
                        issues.append(("warn", "Waiting in the queue.",
                                       "Raise 'Maximum active downloads' in Options → BitTorrent, or move it up."))
                    if seeds == 0 and (avail is None or avail < 1):
                        issues.append(("fail", "No one has the missing pieces right now.",
                                       "Wait for a seed to come online, or find another source of the same file."))
                    if status == "firewalled":
                        issues.append(("warn", "You aren't connectable, so you only reach part of the swarm.",
                                       "See Port check on the Security tab."))
                    if (t.get("dl_limit") or 0) > 0 or glim > 0:
                        issues.append(("warn", "A download speed limit is set (%s/s)." % fmt_bytes(
                            t.get("dl_limit") or glim), "Remove it in qBittorrent if you didn't mean it."))
                    if free is not None and size * (1 - pg) > free:
                        issues.append(("fail", "Not enough disk space to finish (%s free, %s needed)." % (
                            fmt_bytes(free), fmt_bytes(size * (1 - pg))), "Free up space or move the torrent."))
                    trk = (self.trk.get(h) or {}).get("list") or []
                    real = [x for x in trk if "://" in (x.get("url") or "")]
                    if real and all(x.get("status") in TRK_BAD for x in real):
                        issues.append(("warn", "Every tracker is failing.", "Peers can still come from DHT and PeX."))
                    if st == "stalledDL" and not issues:
                        issues.append(("warn", "Stalled: connected peers have nothing you need yet.",
                                       "Usually fixes itself as peers come and go."))
                if last:
                    issues.append(("warn", "You're the last full copy: %d downloader%s can only finish through you." % (
                        leech, "" if leech == 1 else "s"), "Keep it seeding. Smart seeding never stops a rare torrent."))
                best = sorted((p for p in peers if p["tdl"] > 0), key=lambda p: -p["tdl"])[:5]
                name = t.get("name") or ""
                key = re.sub(r"\[.*?\]|\(.*?\)|\b(1080p|2160p|720p|4k|x264|x265|hevc|web-?dl|bluray|amd64|x86_64)\b", " ",
                             name.lower().rsplit(".", 1)[0] if "." in name[-6:] else name.lower())
                key = re.sub(r"[\W_]+", " ", key).strip()      # \W: letters of every alphabet count
                if key:
                    names[key].append(h)
                pt_goal = None
                if t.get("private"):
                    pc = self.cfg["pt"]
                    pt_goal = {"seed_h": round((t.get("seeding_time") or 0) / 3600, 1), "min_h": pc["min_h"],
                               "ratio": t.get("ratio"), "min_ratio": pc["ratio"],
                               "met": (t.get("seeding_time") or 0) >= pc["min_h"] * 3600 or (t.get("ratio") or 0) >= pc["ratio"]}
                out.append({"h": h, "name": name, "state": st, "pg": pg, "size": size, "ratio": t.get("ratio"),
                            "seed_t": t.get("seeding_time"), "dl": t.get("dlspeed") or 0, "ul": t.get("upspeed") or 0,
                            "seeds": seeds, "leech": leech, "avail": avail, "grade": grade, "gwhy": gwhy, "last": last,
                            "rare": seeds <= 3, "issues": [{"sev": a, "msg": b, "fix": c} for a, b, c in issues],
                            "private": bool(t.get("private")), "pt": pt_goal, "cat": t.get("category"),
                            "path": t.get("save_path"), "added": t.get("added_on"), "peers": len(peers),
                            "best": [{"ip": p["ip"], "h": p["h"], "k": p["k"], "cl": p["cl"], "cc": p["cc"],
                                      "city": p["city"], "tdl": p["tdl"], "dl": p["dl"]} for p in best]})
            dupes = []
            for key, hs in names.items():
                if len(hs) > 1:
                    dupes.append({"key": key, "names": [e.torrents[h].get("name") for h in hs],
                                  "sizes": [e.torrents[h].get("size") for h in hs]})
            bysize = collections.defaultdict(list)
            for h, t in e.torrents.items():
                if t.get("size"):
                    bysize[t["size"]].append(h)
            for sz, hs in bysize.items():
                if len(hs) > 1 and not any(set(d["names"]) == {e.torrents[h].get("name") for h in hs} for d in dupes):
                    dupes.append({"key": "same size", "names": [e.torrents[h].get("name") for h in hs],
                                  "sizes": [sz] * len(hs)})
            out.sort(key=lambda x: ("ABCDF?".index(x["grade"]) * -1, -len(x["issues"]), x["name"].lower()))
            return {"torrents": out, "dupes": dupes, "status": status, "free": free}

    def pieces_of(self, h):
        try:
            st = self.e.src.call("torrents/pieceStates", {"hash": h})
        except QbError:
            return None
        n = len(st or [])
        if not n:
            return None
        nb = min(n, 400)
        return {"n": n, "have": sum(1 for s in st if s == 2),
                "b": [round(sum(1 for s in st[b * n // nb:max(b * n // nb + 1, (b + 1) * n // nb)] if s == 2) /
                            max(1, len(st[b * n // nb:max(b * n // nb + 1, (b + 1) * n // nb)])), 2) for b in range(nb)]}

    # ---------------------------------------------------------------- automation
    def _act(self, msg):
        self.note("auto: " + msg)

    def _smart_seed(self):
        c = self.cfg["seed"]
        if not c["on"]:
            return
        stop = []
        with self.e.lock:
            for h, t in self.e.torrents.items():
                if (t.get("progress") or 0) < 1 or t.get("private") or (t.get("state") or "").startswith(("stopped", "paused")):
                    continue
                if (t.get("ratio") or 0) >= float(c["ratio"]) and (t.get("num_complete") or 0) > int(c["rare"]) and \
                        (t.get("seeding_time") or 0) >= float(c["min_h"]) * 3600:
                    stop.append((h, t.get("name"), t.get("ratio")))
        if stop:
            self.e.src.stop([h for h, _, _ in stop])
            for h, n, r in stop:
                self._act("smart seeding stopped “%s” at ratio %.2f (swarm has plenty of seeds)" % (n, r or 0))

    def would_stop(self):
        c = self.cfg["seed"]
        out = []
        with self.e.lock:
            torrents = list(self.e.torrents.values())
        for t in torrents:
            if (t.get("progress") or 0) < 1 or t.get("private") or (t.get("state") or "").startswith(("stopped", "paused")):
                continue
            keep = (t.get("num_complete") or 0) <= int(c["rare"])
            if (t.get("ratio") or 0) >= float(c["ratio"]) and (t.get("seeding_time") or 0) >= float(c["min_h"]) * 3600:
                out.append({"name": t.get("name"), "ratio": t.get("ratio"), "seeds": t.get("num_complete"),
                            "keep": keep})
        return out

    def _hit_and_run(self):
        c = self.cfg["pt"]
        if not c["on"] or self.e.ks.tripped:   # never restart what the kill switch stopped
            return
        go = []
        with self.e.lock:
            for h, t in self.e.torrents.items():
                if not t.get("private") or (t.get("progress") or 0) < 1:
                    continue
                st = t.get("state") or ""
                met = (t.get("seeding_time") or 0) >= float(c["min_h"]) * 3600 or (t.get("ratio") or 0) >= float(c["ratio"])
                if st.startswith(("stopped", "paused")) and not met and \
                        now() - self.hr_t.get(h, 0) > (600 if c.get("restart") else DAY):      # a warning only: once a day
                    self.hr_t[h] = now()
                    go.append((h, t.get("name"), (t.get("seeding_time") or 0) / 3600))
        if go and c.get("restart"):
            self.e.src.start([h for h, _, _ in go])
        for h, n, sh in go:
            self._act("hit-and-run guard: “%s” was stopped after %.1f h of seeding (goal %s h)%s" % (
                n, sh, c["min_h"], ": restarted it" if c.get("restart") else ""))

    def _in_window(self):
        c = self.cfg["sched"]
        if not c["on"]:
            return False
        lt = time.localtime()
        cur = lt.tm_hour * 60 + lt.tm_min
        for w in c.get("windows") or []:
            try:
                a = int(w["from"][:2]) * 60 + int(w["from"][3:5])
                b = int(w["to"][:2]) * 60 + int(w["to"][3:5])
            except (KeyError, ValueError):
                continue
            days = w.get("days") or []
            if a < b and lt.tm_wday in days and a <= cur < b:
                return True
            if a >= b and ((lt.tm_wday in days and cur >= a) or ((lt.tm_wday - 1) % 7 in days and cur < b)):
                return True
        return False

    def _procs(self):
        return {n.lower() for n, _ in running()}

    def _slow(self, on):
        """Switch qBittorrent's alternative speed limits, but leave them on afterwards if you had turned them on yourself."""
        if on:
            self.alt_by_us = "kept" if self.e.src.alt_speed(True) else True
        else:
            if self.alt_by_us is True:
                self.e.src.alt_speed(False)
            self.alt_by_us = None
        self.ban_dirty = True      # saves plus.json with this tick
        return on

    def _sched_game(self):
        g = self.cfg["game"]
        self.game_running = []
        if g["on"] and g.get("procs"):
            run = self._procs()
            self.game_running = [p for p in g["procs"] if p.lower() in run]
        want = self._in_window() or bool(self.game_running)
        if not self.cfg["sched"]["on"] and not g["on"]:
            if self.alt_by_us:
                self._slow(False)
                self._act("scheduler and game mode off: normal speed limits back")
            return
        if want and not self.alt_by_us:
            self._slow(True)
            self._act("slow mode ON (%s)" % ("game/app running: " + ", ".join(self.game_running) if self.game_running
                                              else "scheduled window"))
        elif not want and self.alt_by_us:
            self._slow(False)
            self._act("slow mode off: normal speed limits back")

    def _disk_guard(self):
        c = self.cfg["disk"]
        free = self.e.server.get("free_space_on_disk")
        if not c["on"] and self.disk_stopped:      # switched off: what it stopped is yours to start again
            self.disk_stopped, self.ban_dirty = [], True
        if not c["on"] or free is None:
            return
        lim = float(c["min_gb"]) * GiB
        if free < lim:
            with self.e.lock:
                hs = [h for h, t in self.e.torrents.items() if (t.get("progress") or 0) < 1 and (t.get("state") or "") in (
                    "downloading", "stalledDL", "metaDL", "forcedMetaDL", "forcedDL", "queuedDL", "checkingDL", "allocating")]
            if hs:
                self.e.src.stop(hs)
                self.disk_stopped += [h for h in hs if h not in self.disk_stopped]
                self.ban_dirty = True
                self._act("disk guard: only %s free, stopped %s" % (fmt_bytes(free), many(len(hs), "download")))
                self.alert("done", "Disk almost full (%s free): Seed the World stopped %s." % (fmt_bytes(free), many(len(hs), "download")))
        elif self.disk_stopped and free > lim * 1.2 and c.get("resume") and not self.e.ks.tripped:
            self.e.src.start(self.disk_stopped)
            self._act("disk guard: %s free again, restarted %s" % (fmt_bytes(free), many(len(self.disk_stopped), "download")))
            self.disk_stopped, self.ban_dirty = [], True

    def on_complete(self, h, name):
        self.completed.append(h)
        with self.lock:
            self._wk("done", 1, "add")
        self.alert("done", "Download complete: %s" % name)

    def _auto_move(self, h):
        c = self.cfg["move"]
        if not c["on"]:
            return
        try:
            files = self.e.src.files(h) or []
        except QbError as x:
            self.note("auto-move failed: %s" % x, "err")
            return
        if not files:
            return
        big = max(files, key=lambda f: f.get("size") or 0)
        ext = big.get("name", "").rsplit(".", 1)[-1].lower() if "." in big.get("name", "") else ""
        for r in c.get("rules") or []:
            exts = {x.strip().lower().lstrip(".") for x in (r.get("ext") or "").split(",") if x.strip()}
            if ext and ext in exts and (r.get("path") or "").strip():
                try:
                    self.e.src.set_location([h], r["path"].strip())
                    self._act("moved “%s” (.%s) to %s" % (self.e.torrent_name(h), ext, r["path"].strip()))
                except QbError as x:
                    self.note("auto-move failed: %s" % x, "err")
                return

    def _watch_folder(self):
        c = self.cfg["watch"]
        p = (c.get("path") or "").strip()
        if not c["on"] or not p or not os.path.isdir(p) or self.e.ks.tripped:   # wait for the VPN
            return
        try:
            names = [n for n in os.listdir(p) if n.lower().endswith((".torrent", ".magnet"))]
        except OSError:
            return
        for fn in names[:50]:
            low = fn.lower()
            full = os.path.join(p, fn)
            try:
                st = os.stat(full)
                new = 0 <= time.time() - st.st_mtime < 60      # it may still be being written: browsers start with an empty file
                if not st.st_size or st.st_size > 20 * MiB or self.watch_done.get(full) == st.st_mtime:
                    continue
                with open(full, "rb") as fh:
                    data = fh.read()
            except OSError:      # another program is still busy with it
                continue
            try:
                if low.endswith(".magnet"):
                    links = [ln.strip() for ln in data.decode("utf-8-sig", "replace").splitlines()
                             if ln.strip().lower().startswith("magnet:")]
                    if not links and new:
                        continue
                    if not links:
                        raise QbRefused("no magnet link inside")
                    self.e.src.add_torrent(urls="\n".join(links))
                else:
                    whole = data.startswith(b"d") and data.rstrip().endswith(b"e")
                    if not whole and new:
                        continue
                    if not whole:
                        raise QbRefused("not a .torrent file")
                    self.e.src.add_torrent(data=data, filename=fn)
                end = ".added"
                self._act("watch folder: added %s" % fn)
            except QbRefused as x:
                end = ".failed"
                self.note("watch folder: couldn't add %s (%s)" % (fn, x), "err")
            except QbError as x:      # qBittorrent is away or busy: the file isn't to blame, so keep trying
                if self.watch_done.get(None) != str(x):
                    self.watch_done[None] = str(x)
                    self.note("watch folder: %s Seed the World keeps trying." % sentence(str(x)), "err")
                return
            self.watch_done.pop(None, None)
            try:
                os.replace(full, full + end)
            except OSError:      # it can't be renamed: at least don't add it again every few seconds
                self.watch_done[full] = st.st_mtime

    # ---------------------------------------------------------------- insight: history, profiles, weekly
    def _day(self):
        return time.strftime("%Y-%m-%d")

    def _history_tick(self, peers):
        ss = self.e.server
        ul, dl = ss.get("alltime_ul"), ss.get("alltime_dl")
        d = self.history.setdefault(self._day(), {"ul": 0, "dl": 0, "peers": 0, "cc": 0, "bans": 0, "peak": 0})
        for k in ("ul", "dl", "peers", "cc", "bans", "peak"):
            d.setdefault(k, 0)
        if ul is not None and self.last_ul is not None and 0 <= ul - self.last_ul < 20 * GiB:
            d["ul"] += ul - self.last_ul
        if dl is not None and self.last_dl is not None and 0 <= dl - self.last_dl < 20 * GiB:
            d["dl"] += dl - self.last_dl
        self.last_ul, self.last_dl = ul, dl
        if len(self.today_ips or ()) > 200000 or self.history.get("_day") != self._day():
            self.today_ips, self.today_cc = set(), set()
            self.history["_day"] = self._day()
        if self.today_ips is None:      # the app was restarted today: those met earlier are in the profiles
            self.today_ips = {k for k, pf in self.profiles.items() if time.strftime("%Y-%m-%d", time.localtime(pf[1])) == self._day()}
            self.today_cc = set(self.history.get("_cc") or ())
        for p in peers:
            self.today_ips.add(ip_hash(p["ip"]))
            if p["cc"]:
                self.today_cc.add(p["cc"])
        d["peers"] = max(d["peers"], len(self.today_ips))
        if len(self.today_cc) != len(self.history.get("_cc") or ()):
            self.history["_cc"] = sorted(self.today_cc)
        d["cc"] = max(d["cc"], len(self.today_cc))
        d["peak"] = max(d["peak"], len(peers))
        for k in sorted(k for k in self.history if not k.startswith("_"))[:-400]:
            self.history.pop(k, None)

    def on_connect(self, ip, h):
        k = ip_hash(ip)
        t = round(now())
        day = int(t // DAY)
        pf = self.profiles.get(k)
        if pf is None:
            pf = self.profiles[k] = [t, t, 1, day, [], 0]
        pf[1] = t
        if pf[3] != day:
            pf[2] += 1
            pf[3] = day
        if h[:8] not in pf[4]:
            pf[4] = (pf[4] + [h[:8]])[-20:]
        if len(self.profiles) > 60000:
            for kk in sorted(self.profiles, key=lambda x: self.profiles[x][1])[:10000]:
                self.profiles.pop(kk, None)

    def on_disconnect(self, ip, nbytes):
        pf = self.profiles.get(ip_hash(ip))
        if pf:
            pf[5] += nbytes

    def profile(self, ip):
        pf = self.profiles.get(ip_hash(ip))
        if not pf:
            return None
        return {"first": pf[0], "last": pf[1], "days": pf[2], "torrents": len(pf[4]), "bytes": pf[5]}

    def _week_key(self):
        y, w, _ = datetime.now().isocalendar()
        return "%d-W%02d" % (y, w)

    def _wk(self, metric, v, mode):
        wk = self.week
        if wk.get("key") != self._week_key():
            wk.clear()
            wk.update(key=self._week_key(), c={}, done=[])
        c = wk["c"]
        if mode == "add":
            c[metric] = c.get(metric, 0) + v
        elif mode == "max":
            c[metric] = max(c.get(metric, 0), v)
        elif mode == "min":
            c[metric] = v if metric not in c else min(c[metric], v)

    def challenges(self):
        key = self.week.get("key") or self._week_key()
        idx = sorted(range(len(CHALLENGES)), key=lambda i: hashlib.sha1(("%s%d" % (key, i)).encode()).hexdigest())[:3]
        return [CHALLENGES[i] for i in idx]

    def _week_tick(self, peers):
        ul = self.e.server.get("alltime_ul")
        self._wk("peak", len(peers), "max")
        wk = self.week
        if ul is not None:
            if wk.get("ul0") is None or self.new_qb or ul < wk["ul0"]:      # another qBittorrent has its own total
                wk["ul0"], self.new_qb = ul - wk["c"].get("ul", 0), False
            wk["c"]["ul"] = max(0, ul - wk["ul0"])
        seen = wk.setdefault("seen", {"cc": [], "enc": 0})
        ccs = set(seen["cc"])
        for p in peers:
            if p["cc"]:
                ccs.add(p["cc"])
            if p["ping"] is not None:
                self._wk("ping", p["ping"], "min")
        seen["cc"] = sorted(ccs)
        wk["c"]["cc"] = len(ccs)
        wk["c"]["enc"] = max(wk["c"].get("enc", 0), sum(1 for p in peers if p["enc"]))
        night = self.e.ach.value("night")
        wk["c"]["night"] = night - wk.setdefault("night0", night)
        for cid, text, metric, goal, mode in self.challenges():
            if cid in wk["done"]:
                continue
            v = wk["c"].get(metric)
            if v is not None and (v <= goal if mode == "min" else v >= goal):
                wk["done"].append(cid)
                a = self.e.ach
                a.vals["chal_pts"] = a.vals.get("chal_pts", 0) + CHAL_POINTS
                a._bump("challenges", a.vals.get("challenges", 0) + 1)
                a.dirty = True
                self.e.emit("chal", name=text.replace("{n}", fmt_goal(goal, "bytes") if metric == "ul" else "{:,}".format(goal)),
                            pts=CHAL_POINTS)

    def week_view(self):
        wk = self.week
        out = []
        for cid, text, metric, goal, mode in self.challenges():
            v = (wk.get("c") or {}).get(metric)
            if mode == "min":
                pct = 1.0 if v is not None and v <= goal else (min(0.99, goal / v) if v else 0)
            else:
                pct = min(1.0, (v or 0) / goal)
            g = fmt_goal(goal, "bytes") if metric == "ul" else "{:,}".format(goal)
            vs = fmt_bytes(v or 0) if metric == "ul" else "{:,}".format(v or 0) if metric != "ping" else \
                "%.1f ms" % v if v is not None else "—"
            out.append({"id": cid, "text": text.replace("{n}", g), "value": vs, "goal": g, "pct": pct,
                        "done": cid in (wk.get("done") or []), "pts": CHAL_POINTS})
        y, w, wd = datetime.now().isocalendar()
        left = (7 - wd) * DAY + (DAY - (time.localtime().tm_hour * 3600 + time.localtime().tm_min * 60))
        return {"key": self._week_key(), "list": out, "ends_in": left}

    def report(self):
        days = sorted(k for k in self.history if not k.startswith("_"))
        ago = [(datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(14)]      # real days, not "days with data"
        last7 = [d for d in days if d in ago[:7]]
        prev7 = [d for d in days if d in ago[7:]]
        tot = lambda ds, k: sum((self.history[d] or {}).get(k, 0) for d in ds)
        best = max(days, key=lambda d: self.history[d].get("ul", 0), default=None)
        wk = self.week.get("c") or {}
        ul7, ul_p = tot(last7, "ul"), tot(prev7, "ul")
        bans7 = tot(last7, "bans")      # not the ban list: that has imported ones, and the temporary ones are gone from it
        lines = ["Seed the World weekly report · %s" % time.strftime("%Y-%m-%d"),
                 "Uploaded %s and downloaded %s in the last 7 days%s." % (
                     fmt_bytes(ul7), fmt_bytes(tot(last7, "dl")),
                     (" (%+d%% vs the week before)" % round((ul7 - ul_p) / ul_p * 100)) if ul_p else ""),
                 "Peers from %d countries this week; up to %d connected at once." % (wk.get("cc", 0), wk.get("peak", 0)),
                 ("No threats banned this week." if not bans7 else "%d threat%s banned this week." % (
                     bans7, "" if bans7 == 1 else "s"))]
        if best and self.history[best].get("ul"):
            lines.append("Best day ever: %s with %s uploaded." % (best, fmt_bytes(self.history[best].get("ul", 0))))
        return {"days": [dict(self.history[d], day=d) for d in days[-60:]], "text": "\n".join(lines),
                "ul7": ul7, "dl7": tot(last7, "dl"), "best": best,
                "best_ul": self.history[best].get("ul", 0) if best else 0,
                "lifetime": {"ul": self.e.server.get("alltime_ul"), "dl": self.e.server.get("alltime_dl"),
                             "ratio": self.e.server.get("global_ratio")},
                "per_torrent": sorted(({"name": t.get("name"), "ratio": t.get("ratio"), "ul": t.get("uploaded"),
                                        "seed_t": t.get("seeding_time")} for t in self.e.torrents.values()),
                                      key=lambda x: -(x["ul"] or 0))[:15]}

    # ---------------------------------------------------------------- phone alerts
    def alert(self, kind, text):
        a = self.cfg["alerts"]
        if not a["ev"].get(kind):
            return
        if not any(self.secret.get(k) for k in SECRET_KEYS):
            return
        self.alert_q.append((kind, text))

    def on_event(self, kind, kw):
        if kind == "ks" and kw.get("level") == "alert":
            self.alert("ks", "Kill switch: %s" % kw.get("msg"))
        elif kind == "ban" and not kw.get("reason", "").startswith(("rule", "auto", "blocklist")):
            self.alert("ban", "Banned %s (%s)" % (kw.get("ip"), kw.get("cl") or "?"))
        elif kind == "ach":
            self.alert("ach", "Achievement: %s · %s" % (kw.get("name"), kw.get("tier_name")))

    def _send(self, text):
        out = []
        s = self.secret
        jobs = []
        if s.get("ntfy"):
            jobs.append(("ntfy", s["ntfy"], text.encode("utf-8"), {"Title": "Seed the World", "Tags": "satellite"}))
        if s.get("discord"):
            jobs.append(("Discord", s["discord"], json.dumps({"content": text[:1900], "username": "Seed the World",
                                                                     "allowed_mentions": {"parse": []}}).encode(),
                         {"Content-Type": "application/json"}))
        if s.get("tg_token") and self.cfg["alerts"].get("tg_chat"):
            jobs.append(("Telegram", "https://api.telegram.org/bot%s/sendMessage" % s["tg_token"],
                         json.dumps({"chat_id": self.cfg["alerts"]["tg_chat"], "text": text[:3900]}).encode(),
                         {"Content-Type": "application/json"}))
        for name, url, body, hdr in jobs:
            if not url.startswith(("http://", "https://")):
                out.append((name, False, "not an http(s) address"))
                continue
            try:
                hdr = dict(hdr, **{"User-Agent": "SeedTheWorld/" + VERSION})
                with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=hdr), timeout=10) as r:
                    r.read(2048)
                out.append((name, True, ""))
            except Exception as x:
                out.append((name, False, str(x)[:120]))
        for name, ok, err in out:
            self.alert_log.appendleft({"t": now(), "to": name, "ok": ok, "err": err, "text": text[:140]})
        return out

    def _alert_worker(self):
        while True:
            time.sleep(1)
            while self.alert_q:
                kind, text = self.alert_q.popleft()
                try:
                    self._send(text)
                except Exception:
                    traceback.print_exc()

    # ---------------------------------------------------------------- API
    def get(self, part, q):
        e = self.e
        if part == "guard":
            with e.lock:
                peers = e.peer_views("all")
                rules = []
                for r in self.cfg["rules"]:
                    m = self.matches(r, peers)
                    rules.append(dict(r, now=len(m), sample=[{"ip": p["ip"], "cl": p["cl"], "cc": p["cc"],
                                                              "s": self.score(p)["s"]} for p in m[:4]]))
                dist = collections.Counter(min(4, self.score(p)["s"] // 20) for p in peers)
                top = sorted(peers, key=lambda p: -self.score(p)["s"])[:12]
                tags = collections.Counter(t for p in peers for t in self.score(p)["tags"])
                bq = (q.get("q") or [""])[0]
                bans = self.find_bans(bq)
                return {"rules": rules, "fields": RULE_FIELDS, "dist": [dist.get(i, 0) for i in range(5)],
                        "tags": dict(tags), "n": len(peers),
                        "top": [dict(p, ts=self.score(p)["s"], why=self.score(p)["why"]) for p in top if self.score(p)["s"]],
                        "bans": bans[:300], "nbans": len(self.banlist), "nmatch": len(bans), "q": bq, "bl": self.cfg["bl"],
                        "bl_ranges": len(self.bl[4][0]) + len(self.bl[6][0]),
                        "bl_now": sum(1 for p in peers if self.bl_match(p["ip"])), "crawl": self.cfg["crawl"],
                        "log": list(self.log)[:30]}
        if part == "bans":      # all of them, for the export and the search box
            with self.lock:
                return {"bans": self.find_bans((q.get("q") or [""])[0])}
        if part == "privacy":
            with e.lock:
                return {"leak": self.leak, "port": self.port_check(), "trackers": self.tracker_audit(),
                        "isp": list(self.isp)[-180:], "boot_guard": self.cfg["boot_guard"], "vpn": self.vpn_on()}
        if part == "torrents":
            return dict(self.torrents_report(), pt=self.cfg["pt"])
        if part == "pieces":
            return self.pieces_of((q.get("h") or [""])[0]) or {}
        if part == "automate":
            ss = e.server
            if e.error is None:      # else the page would wait for an answer that isn't coming
                try:
                    self.rss_seen = (e.src.rss_rules() or {}, e.src.rss_feeds() or {})
                except QbError:
                    pass
            rss, feeds = self.rss_seen
            return {"cfg": {k: self.cfg[k] for k in SECTIONS},
                    "would_stop": self.would_stop(), "game_running": self.game_running, "in_window": self._in_window(),
                    "alt_on": ss.get("use_alt_speed_limits"), "alt": {"dl": (e.prefs or {}).get("alt_dl_limit"),
                                                                       "ul": (e.prefs or {}).get("alt_up_limit")},
                    "free": ss.get("free_space_on_disk"), "watch_ok": os.path.isdir(self.cfg["watch"].get("path") or ""),
                    "rss": rss, "feeds": flat_feeds(feeds),
                    "rss_off": any((e.prefs or {}).get(k) is False for k in ("rss_processing_enabled", "rss_auto_downloading_enabled")),
                    "log": [x for x in self.log if x["msg"].startswith(("auto:", "watch folder", "automation"))][:40],
                    "demo": self.demo}
        if part == "insight":
            with e.lock:
                return {"report": self.report(), "week": self.week_view()}
        if part == "settings":
            a = self.cfg["alerts"]
            return {"alerts": {"ev": a["ev"], "tg_chat": a.get("tg_chat", ""),
                               "set": {k: bool(self.secret.get(k)) for k in SECRET_KEYS}},
                    "alert_log": list(self.alert_log)[:20], "dpapi": sys.platform == "win32",
                    "qb": {"url": getattr(e.src, "url", None), "user": getattr(e.src, "user", None),
                           "saved": bool((e.cfg.get("qb") or {}).get("url"))}, "demo": self.demo,
                    "boot_guard": self.cfg["boot_guard"]}
        if part == "qbsetup":
            return e.qbsetup.status()
        if part == "update":
            e.page_t = now()
            return e.upd.view()
        if part == "places":
            return e.places.view()
        return {"error": "unknown part"}

    def post(self, d):
        a = d.get("action")
        e = self.e
        if a == "update":
            return e.upd.post(d)
        if a == "rules":
            rules, hits = [], {r.get("id"): r.get("hits") or 0 for r in self.cfg["rules"]}      # the page's count can be a few seconds old
            for r in (d.get("rules") or [])[:40]:
                if not isinstance(r, dict):
                    continue
                conds = [{"f": c.get("f"), "v": c.get("v")} for c in (r.get("all") or [])[:8]
                         if isinstance(c, dict) and c.get("f") in RULE_FIELDS]
                if not conds:
                    continue   # a rule without conditions would never be safe to run
                rules.append({"id": str(r.get("id") or "r%d" % random.randint(1000, 9999))[:16],
                              "name": str(r.get("name") or "Rule")[:60], "on": bool(r.get("on")), "all": conds,
                              "act": "ban", "dur": max(0, int(r.get("dur") or 0))})
                rules[-1]["hits"] = hits.get(rules[-1]["id"], 0)
            self.cfg["rules"] = rules
            self.save_cfg()
            return {"ok": True}
        if a == "ban":
            keys = [(str(x[0]), str(x[1])) for x in (d.get("peers") or [])[:500] if isinstance(x, list) and len(x) == 2]
            dur = max(0, int(d.get("dur") or 0))
            n = e.ban(keys, reason=str(d.get("reason") or "banned by you")[:80], until=(now() + dur) if dur else 0, src="manual")
            return {"banned": n}
        if a == "crawl_add":
            asn = str(d.get("asn") or "").split(" ")[0].strip().upper()
            if not re.fullmatch(r"AS\d{1,10}", asn):
                return {"error": "not an AS number"}
            if asn not in self.cfg["crawl"]["asns"]:
                self.cfg["crawl"]["asns"].append(asn)
                self.save_cfg()
            return {"ok": True}
        if a == "unban":
            if isinstance(d.get("q"), str):      # everything the search box finds, also what doesn't fit on the page
                return {"n": self.unban([b["ip"] for b in self.find_bans(d["q"])])}
            return {"n": self.unban([str(x) for x in d.get("ips") or []])}
        if a == "ban_note":
            with self.lock:
                b = self.banlist.get(str(d.get("ip")))
                if b:
                    b["note"] = str(d.get("note") or "")[:200]
                    self.ban_dirty = True
                    if "until" in d:
                        b["until"] = (now() + int(d["until"])) if int(d["until"] or 0) else 0
            return {"ok": bool(b)}
        if a == "import":
            return self.import_bans(str(d.get("text") or ""), str(d.get("note") or "")[:100])
        if a == "bl":
            subs = []
            for s in (d.get("subs") or [])[:10]:
                u = str(s.get("url") or "").strip()
                if urllib.parse.urlsplit(u).scheme not in ("http", "https", "demo"):
                    continue
                old = next((x for x in self.cfg["bl"]["subs"] if x["url"] == u), {})
                subs.append(dict(old, url=u, name=str(s.get("name") or "")[:40], on=bool(s.get("on", True))))
            self.cfg["bl"]["subs"] = subs
            self.cfg["bl"]["auto_ban"] = bool(d.get("auto_ban"))
            self.save_cfg()
            threading.Thread(target=self._bl_load, daemon=True).start()
            return {"ok": True}
        if a == "crawl":
            self.cfg["crawl"] = {"asns": [x.strip().upper() for x in (d.get("asns") or []) if
                                          re.fullmatch(r"AS\d{1,10}", x.strip().upper())][:500],
                                 "learn": bool(d.get("learn"))}
            self.save_cfg()
            return {"ok": True}
        if a == "leak":
            return self.leak_test()
        if a == "boot_guard":
            self.cfg["boot_guard"] = bool(d.get("on"))
            self.save_cfg()
            return {"ok": True}
        if a == "auto":
            sec = d.get("sec")
            if sec in SECTIONS and isinstance(d.get("cfg"), dict):
                new, old = dict(self.cfg[sec], **d["cfg"]), self.cfg[sec]
                for k, v in PLUS_DEFAULTS[sec].items():      # an empty number box: what it was, not zero
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        new[k] = number(new.get(k), old[k])
                self.cfg[sec] = clean_section(sec, new)
                self.save_cfg()
                self.timers["auto"] = 0
                return {"ok": True, "cfg": self.cfg[sec]}
            return {"error": "bad section"}
        if a == "alt_limits":
            e.src.set_prefs({"alt_dl_limit": max(0, int(d.get("dl") or 0)) * 1024,
                             "alt_up_limit": max(0, int(d.get("ul") or 0)) * 1024})
            e.timers["prefs"] = 0
            return {"ok": True}
        if a == "rss_rule":
            name = str(d.get("name") or "").strip()[:80]
            if not name:
                return {"error": "name it first"}
            if name in (e.src.rss_rules() or {}):      # qBittorrent would replace it without a word
                return {"error": "There's already a rule called “%s”. Pick another name, or delete that one first." % name}
            r = d.get("rule") or {}
            rule = {"enabled": bool(r.get("enabled", True)), "mustContain": str(r.get("mustContain") or ""),
                    "mustNotContain": str(r.get("mustNotContain") or ""), "useRegex": bool(r.get("useRegex")),
                    "episodeFilter": str(r.get("episodeFilter") or ""), "smartFilter": bool(r.get("smartFilter")),
                    "affectedFeeds": [str(x) for x in (r.get("affectedFeeds") or [])][:20],
                    "savePath": str(r.get("savePath") or ""), "assignedCategory": str(r.get("assignedCategory") or ""),
                    "addPaused": bool(r.get("addPaused"))}
            e.src.rss_set_rule(name, rule)
            return {"ok": True}
        if a == "rss_on":
            on = {"rss_processing_enabled": True, "rss_auto_downloading_enabled": True}
            e.src.set_prefs(on)
            with e.lock:
                e.prefs = {**(e.prefs or {}), **on}      # the page asks again straight away
            e.timers["prefs"] = 0
            return {"ok": True}
        if a == "rss_del":
            e.src.rss_remove_rule(str(d.get("name") or ""))
            return {"ok": True}
        if a == "rss_feed":
            u = str(d.get("url") or "").strip()
            if urllib.parse.urlsplit(u).scheme not in ("http", "https"):
                return {"error": "needs an http(s) address"}
            e.src.rss_add_feed(u)
            return {"ok": True}
        if a == "alerts":
            al = self.cfg["alerts"]
            for k in SECRET_KEYS:
                if k in d:
                    v = str(d[k] or "").strip()
                    if v and urllib.parse.urlsplit(v).scheme not in ("http", "https") and k != "tg_token":
                        return {"error": "%s needs an http(s) address" % k}
                    self.secret[k] = v
            if "tg_chat" in d:
                al["tg_chat"] = str(d["tg_chat"] or "")[:40]
            if isinstance(d.get("ev"), dict):
                al["ev"] = {k: bool(d["ev"].get(k)) for k in PLUS_DEFAULTS["alerts"]["ev"]}
            self.save_cfg()
            return {"ok": True, "saved_encrypted": sys.platform == "win32"}
        if a == "alert_test":
            res = self._send("Seed the World test alert: if you can read this, alerts work.")
            return {"results": [{"to": n, "ok": ok, "err": err} for n, ok, err in res] or
                    [{"to": "-", "ok": False, "err": "no alert service set up"}]}
        if a == "see":
            return e.places.see(d)
        if a == "setup":
            return self.setup(d)
        if a in ("qb_install", "qb_configure", "qb_start"):
            pw = d.get("password")
            return e.qbsetup.start(a[3:], {"vpn": bool(d.get("vpn", True)), "replace": bool(d.get("replace")),
                                           "password": pw if isinstance(pw, str) else ""})
        if a == "qb_cancel":
            return e.qbsetup.cancel()
        if a == "qb_browse":
            return e.qbsetup.browse()
        if a == "qb_detected":
            return e.qbsetup.connect_detected()
        return {"error": "unknown action"}

    def setup(self, d):
        e = self.e
        if e.demo:
            return {"error": "the demo doesn't use qBittorrent"}
        url = str(d.get("url") or "").strip()
        try:      # copied from a browser, or typed without the http://
            pu = urllib.parse.urlsplit(url if "://" in url else "http://" + url)
            url = urllib.parse.urlunsplit((pu.scheme, pu.netloc, pu.path.rstrip("/"), "", ""))
            ok = pu.scheme in ("http", "https") and pu.hostname and pu.port != 0 and url.isascii() and " " not in url
        except ValueError:
            ok = False
        if not ok:
            return {"error": "Enter the Web UI address, e.g. http://127.0.0.1:8080"}
        user, pw = str(d.get("user") or "").strip(), str(d.get("password") or "")
        qb = QBittorrent(url, user or None, pw or None)
        try:
            ver = qb.version()
        except QbError as x:
            return {"error": "Something answers at that address, but it isn't qBittorrent's Web UI." if "not found:" in str(x) else str(x)}
        e.use_qb(url, user, pw)
        self.note("connected to qBittorrent %s at %s" % (ver, url))
        return {"ok": True, "version": ver, "saved_password": bool(pw and sys.platform == "win32")}


# --------------------------------------------------------------------------- qBittorrent setup wizard
# Finds qBittorrent (installed, portable, running or picked by hand), installs it with winget if it's missing, and
# turns on its Web UI for this PC only with a random password that Seed the World keeps encrypted.

QB_WINGET_ID = "qBittorrent.qBittorrent"
QB_DOWNLOAD_URL = "https://www.qbittorrent.org/download"
NO_WINDOW = 0x08000000


def _ps_json(cmd, timeout=20):
    """Run a PowerShell command that prints JSON and return what it printed, parsed (None on any failure)."""
    if sys.platform != "win32":
        return None
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd],
                           capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
        txt = r.stdout.decode("utf-8", "replace").strip()
        return json.loads(txt) if txt else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def norm_path(p):
    return os.path.normcase(os.path.abspath(p)) if p else ""


def qb_processes():
    """[{pid, exe, cmd}] for every running qbittorrent.exe."""
    v = _ps_json("@(Get-CimInstance Win32_Process -Filter \"Name='qbittorrent.exe'\" | "
                 "Select-Object ProcessId,ExecutablePath,CommandLine) | ConvertTo-Json -Compress")
    if isinstance(v, dict):
        v = [v]
    return [{"pid": int(p.get("ProcessId") or 0), "exe": p.get("ExecutablePath") or "", "cmd": p.get("CommandLine") or ""}
            for p in (v or []) if isinstance(p, dict)]


def qb_cmd_opts(cmd):
    """The --profile and --configuration options a qBittorrent command line was started with."""
    out = {}
    for opt in ("profile", "configuration"):
        m = re.search(r'--%s(?:=|\s+)(?:"([^"]*)"|(\S+))' % opt, cmd or "")
        if m:
            out[opt] = m.group(1) if m.group(1) is not None else m.group(2)
    return out


def exe_version(path):
    """File version of an exe, like '5.2.2' ('' if unknown)."""
    if sys.platform != "win32" or not path:
        return ""
    try:
        v = ctypes.windll.version
        n = v.GetFileVersionInfoSizeW(path, None)
        if not n:
            return ""
        buf = ctypes.create_string_buffer(n)
        if not v.GetFileVersionInfoW(path, 0, n, buf):
            return ""
        p, ln = ctypes.c_void_p(), ctypes.c_uint()
        if not v.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(ln)) or not p.value:
            return ""
        ffi = ctypes.cast(p, ctypes.POINTER(ctypes.c_uint32 * 4)).contents
        ms, ls = ffi[2], ffi[3]
        parts = [ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF]
        while len(parts) > 3 and parts[-1] == 0:
            parts.pop()
        return ".".join(map(str, parts))
    except Exception:
        return ""


def is_qb_exe(path):
    """True for qBittorrent's own program (by name, or by the product name inside the exe)."""
    if not path or not os.path.isfile(path) or not path.lower().endswith(".exe"):
        return False
    if os.path.basename(path).lower() == "qbittorrent.exe":
        return True
    try:
        with open(path, "rb") as fh:
            fh.seek(max(0, os.path.getsize(path) - 4 * 1024 * 1024))  # the version resource sits near the end
            return "qBittorrent".encode("utf-16-le") in fh.read()
    except OSError:
        return False


def qb_installed_exe():
    """qbittorrent.exe from the installer's registry keys or the usual folders ('' if none)."""
    if sys.platform != "win32":
        return ""
    cands = []
    try:
        import winreg
        for hive, key, val in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\qBittorrent", "InstallLocation"),
                               (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\qBittorrent", "InstallLocation"),
                               (winreg.HKEY_CURRENT_USER, r"SOFTWARE\qBittorrent", "InstallLocation")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    cands.append(os.path.join(winreg.QueryValueEx(k, val)[0], "qbittorrent.exe"))
            except OSError:
                pass
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for base in (r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\qBittorrent",
                         r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\qBittorrent"):
                try:
                    with winreg.OpenKey(hive, base) as k:
                        icon = str(winreg.QueryValueEx(k, "DisplayIcon")[0])
                        cands.append(icon.split(",")[0].strip().strip('"'))
                except OSError:
                    pass
    except ImportError:
        pass
    for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        if os.environ.get(env):
            cands.append(os.path.join(os.environ[env], "qBittorrent", "qbittorrent.exe"))
    if os.environ.get("LOCALAPPDATA"):
        cands.append(os.path.join(os.environ["LOCALAPPDATA"], "Programs", "qBittorrent", "qbittorrent.exe"))
    return next((c for c in cands if c and os.path.isfile(c)), "")


def ini_get(text, section, key):
    sec = None
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1]
        elif sec == section and s.startswith(key + "="):
            v = s[len(key) + 1:]
            return v[1:-1] if len(v) > 1 and v[0] == v[-1] == '"' else v
    return None


def ini_set(text, section, values):
    """Set key=value lines in one [section] of a qBittorrent.ini and leave every other line exactly as it was."""
    lines = (text or "").splitlines()
    start = next((i for i, l in enumerate(lines) if l.strip() == "[%s]" % section), None)
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ([""] if lines else []) + ["[%s]" % section] + ["%s=%s" % kv for kv in values.items()]
        return "\r\n".join(lines) + "\r\n"
    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
    todo = dict(values)
    for i in range(start + 1, end):
        k = lines[i].split("=", 1)[0].strip()
        if k in todo:
            lines[i] = "%s=%s" % (k, todo.pop(k))
    last = end
    while last - 1 > start and not lines[last - 1].strip():
        last -= 1
    lines[last:last] = ["%s=%s" % kv for kv in todo.items()]
    return "\r\n".join(lines) + "\r\n"


def qb_password_hash(pw):
    """qBittorrent's own Web UI password format: PBKDF2-HMAC-SHA512, 100 000 rounds, 16-byte salt."""
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha512", pw.encode("utf-8"), salt, 100000, 64)
    return '"@ByteArray(%s:%s)"' % (base64.b64encode(salt).decode(), base64.b64encode(key).decode())


def qb_password_check(pw, stored):
    """True if pw matches a Password_PBKDF2 value from qBittorrent.ini (checked here, nothing sent anywhere)."""
    try:
        inner = stored.strip('"')
        inner = inner[inner.index("(") + 1:inner.rindex(")")]
        salt_b64, key_b64 = inner.split(":", 1)
        salt, key = base64.b64decode(salt_b64), base64.b64decode(key_b64)
    except (ValueError, TypeError, AttributeError):
        return False
    got = hashlib.pbkdf2_hmac("sha512", (pw or "").encode("utf-8"), salt, 100000, len(key))
    return hmac.compare_digest(got, key)


def qb_webui_layout(text, ver=""):
    """Where this qBittorrent keeps its Web UI settings. Up to 5.2: [Preferences] WebUI\\Port=…
    From 5.3 (settings migration 12): a [WebUI] section of its own, Port=… An unknown layout breaks setup, so a
    file that has either one wins over the version number."""
    t = text or ""
    if re.search(r"^\[WebUI\]\s*$", t, re.M):
        return "new"
    if re.search(r"^WebUI\\", t, re.M):
        return "old"
    try:
        v = tuple(int(x) for x in re.findall(r"\d+", ver or "")[:2])
    except ValueError:
        v = ()
    return "new" if v >= (5, 3) else "old"


def wu_get(text, key, layout):
    return ini_get(text, "WebUI", key) if layout == "new" else ini_get(text, "Preferences", "WebUI\\" + key)


def wu_set(text, values, layout):
    if layout == "new":
        return ini_set(text, "WebUI", values)
    return ini_set(text, "Preferences", {"WebUI\\" + k: v for k, v in values.items()})


def qb_webui(text, ver=""):
    """What qBittorrent.ini says about its Web UI, and the address Seed the World should use to reach it."""
    layout = qb_webui_layout(text, ver)
    g = lambda k: wu_get(text, k, layout)
    port = g("Port") or ""
    port = int(port) if port.isdigit() else 8080
    addr = (g("Address") or "*").strip()
    host = "127.0.0.1" if addr in ("", "*", "0.0.0.0", "::", "::1", "localhost", "127.0.0.1") else addr
    if ":" in host:
        host = "[%s]" % host
    https = g("HTTPS\\Enabled") == "true"
    return {"enabled": g("Enabled") == "true", "port": port, "address": addr,
            "bypass": g("LocalHostAuth") == "false", "login": bool(g("Password_PBKDF2")),
            "hash": g("Password_PBKDF2") or "", "user": g("Username") or "admin", "https": https,
            "url": "%s://%s:%d" % ("https" if https else "http", host, port), "layout": layout}


def port_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def pid_alive(pid):
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return bool(ok) and code.value == 259  # STILL_ACTIVE


def close_gracefully(pids):
    """Ask programs to quit the way Windows installers do (Restart Manager): they save and exit normally."""
    if sys.platform != "win32" or not pids:
        return False
    try:
        import ctypes.wintypes as w

        class FT(ctypes.Structure):
            _fields_ = [("lo", w.DWORD), ("hi", w.DWORD)]

        class RMP(ctypes.Structure):
            _fields_ = [("pid", w.DWORD), ("start", FT)]

        k, rm = ctypes.windll.kernel32, ctypes.WinDLL("rstrtmgr")
        procs = []
        for pid in pids:
            h = k.OpenProcess(0x1000, False, pid)
            if not h:
                continue
            c, x1, x2, x3 = FT(), FT(), FT(), FT()
            k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(x1), ctypes.byref(x2), ctypes.byref(x3))
            k.CloseHandle(h)
            procs.append(RMP(pid, c))
        if not procs:
            return True
        sess, key = w.DWORD(), ctypes.create_unicode_buffer(64)
        if rm.RmStartSession(ctypes.byref(sess), 0, key):
            return False
        try:
            arr = (RMP * len(procs))(*procs)
            if rm.RmRegisterResources(sess, 0, None, len(procs), arr, 0, None):
                return False
            return rm.RmShutdown(sess, 0, None) == 0
        finally:
            rm.RmEndSession(sess)
    except Exception:
        return False


def start_detached(cmd, env=None, what="qBittorrent"):
    """Start a program that keeps running after Seed the World quits (breaks away from any job Seed the World is in)."""
    base = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    for flags in (base | 0x01000000, base):  # + CREATE_BREAKAWAY_FROM_JOB, refused if the job doesn't allow it
        try:
            return subprocess.Popen(cmd, cwd=os.path.dirname(cmd[0]), env=env, close_fds=True, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        except OSError as x:
            err = x
    raise QbError("Couldn't start %s: %s" % (what, err))


_browse_lock = threading.Lock()


def pick_file(title, start_dir=None):
    """Windows' own Open dialog, in front of the dashboard window. Returns the chosen path or None."""
    if sys.platform != "win32":
        return None
    import ctypes.wintypes as w

    class OFN(ctypes.Structure):
        _fields_ = [("lStructSize", w.DWORD), ("hwndOwner", w.HWND), ("hInstance", w.HINSTANCE),
                    ("lpstrFilter", ctypes.c_void_p), ("lpstrCustomFilter", ctypes.c_void_p), ("nMaxCustFilter", w.DWORD),
                    ("nFilterIndex", w.DWORD), ("lpstrFile", ctypes.c_void_p), ("nMaxFile", w.DWORD),
                    ("lpstrFileTitle", ctypes.c_void_p), ("nMaxFileTitle", w.DWORD), ("lpstrInitialDir", w.LPCWSTR),
                    ("lpstrTitle", w.LPCWSTR), ("Flags", w.DWORD), ("nFileOffset", w.WORD), ("nFileExtension", w.WORD),
                    ("lpstrDefExt", w.LPCWSTR), ("lCustData", w.LPARAM), ("lpfnHook", ctypes.c_void_p),
                    ("lpTemplateName", w.LPCWSTR), ("pvReserved", ctypes.c_void_p), ("dwReserved", w.DWORD),
                    ("FlagsEx", w.DWORD)]

    flt = ctypes.create_unicode_buffer("qBittorrent (qbittorrent.exe)\0qbittorrent.exe\0Programs (*.exe)\0*.exe\0\0")
    buf = ctypes.create_unicode_buffer(1024)
    o = OFN()
    o.lStructSize = ctypes.sizeof(OFN)
    o.hwndOwner = ctypes.windll.user32.GetForegroundWindow()  # the dashboard window the click came from
    o.lpstrFilter = ctypes.cast(flt, ctypes.c_void_p)
    o.lpstrFile = ctypes.cast(buf, ctypes.c_void_p)
    o.nMaxFile = 1024
    o.lpstrTitle = title
    o.lpstrInitialDir = start_dir if start_dir and os.path.isdir(start_dir) else None
    # explorer style, file and path must exist, no read-only box, don't change our folder, don't add to Recent
    o.Flags = 0x80000 | 0x1000 | 0x800 | 0x4 | 0x8 | 0x2000000
    ole = ctypes.windll.ole32
    ole.CoInitializeEx(None, 2)
    try:
        return buf.value if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(o)) else None
    finally:
        ole.CoUninitialize()


class QbSetup:
    """The 'NO SIGNAL' wizard: install, set up, browse for or connect to qBittorrent."""

    def __init__(self, eng):
        self.e = eng
        self.lock = threading.Lock()
        self.job = None
        self.cancelled = False
        self._procs = (0.0, [])

    # -- what's on this PC
    def procs(self, fresh=False):
        t, ps = self._procs
        if fresh or not t or ticking() - t > 3:
            ps = qb_processes()
            self._procs = (ticking(), ps)
        return ps

    def target(self, fresh=False):
        """Which qBittorrent we set up: its exe, profile folder, settings file and running processes."""
        cfg = self.e.cfg
        exe = cfg.get("qb_exe") if cfg.get("qb_exe") and os.path.isfile(cfg["qb_exe"]) else ""
        profile, conf = cfg.get("qb_profile") or "", cfg.get("qb_configuration") or ""
        procs = self.procs(fresh)
        if not exe:
            plain = [p for p in procs if p["exe"] and not qb_cmd_opts(p["cmd"]).get("profile")]
            exe = (plain or [p for p in procs if p["exe"]] or [{"exe": ""}])[0]["exe"] or qb_installed_exe()
        if exe and not profile:
            mine = [p for p in procs if norm_path(p["exe"]) == norm_path(exe)]
            opts = [qb_cmd_opts(p["cmd"]) for p in mine]
            if mine and all(o.get("profile") for o in opts) and len({o["profile"] for o in opts}) == 1:
                profile, conf = opts[0]["profile"], opts[0].get("configuration", conf)
        portable = bool(exe and not profile and os.path.isdir(os.path.join(os.path.dirname(exe), "profile")))
        root = profile or (os.path.join(os.path.dirname(exe), "profile") if portable else "")
        name = "qBittorrent%s.ini" % ("_" + conf if conf else "")
        if root:
            ini = os.path.join(root, "qBittorrent", "config", name)
        else:
            ini = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "qBittorrent", name)

        def same_instance(p):
            if norm_path(p["exe"]) != norm_path(exe):
                return False
            o = qb_cmd_opts(p["cmd"])
            return norm_path(o.get("profile")) == norm_path(profile) and (o.get("configuration") or "") == conf
        running = [p["pid"] for p in procs if exe and same_instance(p)]
        args = (["--profile=%s" % profile] if profile else []) + (["--configuration=%s" % conf] if conf else [])
        return {"exe": exe, "profile": profile, "portable": portable, "ini": ini, "running": running, "args": args}

    def status(self):
        e = self.e
        st = {"demo": e.demo, "connected": not e.demo and e.error is None and e.ticks > 0, "qb_error": e.error,
              "url": getattr(e.src, "url", ""), "win": sys.platform == "win32", "job": self.job_view()}
        if e.demo or sys.platform != "win32":
            return st
        t = self.target()
        text = load_text(t["ini"]) if t["exe"] else ""
        wu = qb_webui(text, exe_version(t["exe"]))
        st.update({"exe": t["exe"], "version": exe_version(t["exe"]), "portable": t["portable"], "profile": t["profile"],
                   "ini": t["ini"], "ini_found": bool(text), "running": bool(t["running"]),
                   "webui": {k: wu[k] for k in ("enabled", "port", "address", "bypass", "login", "user", "https", "url")},
                   "bound": ini_get(text, "BitTorrent", "Session\\InterfaceName") or "",
                   "vpn": next((a["name"] for a in list_adapters() if a["up"] and is_vpn_adapter(a)), ""),
                   "winget": bool(self.winget()), "picked": bool(e.cfg.get("qb_exe"))})
        return st

    def winget(self):
        w = os.environ.get("SWARMSCOPE_WINGET")  # tests point this at a stand-in
        if w:
            return w
        return shutil.which("winget") or next((p for p in [os.path.join(os.environ.get("LOCALAPPDATA", ""),
                                               "Microsoft", "WindowsApps", "winget.exe")] if os.path.isfile(p)), "")

    # -- jobs (run in the background; the wizard polls status())
    def job_view(self):
        j = self.job
        return dict(j, log=list(j["log"])) if j else None

    def start(self, kind, opts):
        if self.e.demo:
            return {"error": "the demo doesn't use qBittorrent"}
        if sys.platform != "win32":
            return {"error": "automatic setup is Windows-only for now"}
        with self.lock:
            if self.job and self.job["state"] == "running":
                return {"error": "setup is already running"}
            self.cancelled = False
            self.job = {"kind": kind, "state": "running", "msg": "starting…", "log": [], "hint": "", "t0": now()}
        threading.Thread(target=self._run, args=(kind, opts), daemon=True, name="qbsetup").start()
        return {"ok": True}

    def cancel(self):
        self.cancelled = True
        return {"ok": True}

    def _say(self, msg, hint=None):
        j = self.job
        j["msg"] = msg
        if hint is not None:
            j["hint"] = hint
        j["log"].append([round(now(), 1), msg])
        self.e.emit("sys", msg="setup: " + msg)

    def _wait(self, cond, secs, every=1.0):
        end = ticking() + secs
        while ticking() < end:
            if self.cancelled:
                raise QbError("Setup cancelled.")
            if cond():
                return True
            time.sleep(every)
        return cond()

    def _run(self, kind, opts):
        j = self.job
        try:
            if kind == "start":
                self._start()
            else:
                if kind == "install":
                    self._install()
                self._configure(bool(opts.get("vpn", True)), opts.get("password") or "", bool(opts.get("replace")))
            j["state"] = "done"
        except QbError as x:
            j["state"], j["msg"] = "error", str(x)
            j["log"].append([round(now(), 1), str(x)])
        except Exception as x:
            traceback.print_exc()
            j["state"], j["msg"] = "error", "Setup failed: %s" % x
        j["hint"] = ""
        self._procs = (0.0, [])

    def _install(self):
        if self.target(True)["exe"]:
            self._say("qBittorrent is already installed.")
            return
        wg = self.winget()
        if not wg:
            webbrowser.open(QB_DOWNLOAD_URL)
            self._say("Install qBittorrent from the page that just opened.",
                      "Seed the World carries on by itself as soon as qBittorrent is installed.")
            if not self._wait(lambda: self.target(True)["exe"], 1800, 3):
                raise QbError("qBittorrent wasn't installed within 30 minutes.")
            return
        self._say("Downloading and installing the latest qBittorrent…",
                  "Windows will ask for permission to install it. Click Yes.")
        cmd = [wg, "install", "--id", QB_WINGET_ID, "--exact", "--source", "winget", "--silent",
               "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"]
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 creationflags=NO_WINDOW)
        except OSError as x:
            raise QbError("Couldn't start the Windows installer (winget): %s" % x)
        out = []
        threading.Thread(target=lambda: out.extend(p.stdout), daemon=True).start()
        if not self._wait(lambda: p.poll() is not None, 1200, 1):
            p.kill()
            raise QbError("The install took more than 20 minutes and was stopped.")
        if not self.target(True)["exe"]:
            lines = [l for l in (b"".join(out).decode("utf-8", "replace").replace("\r", "\n")).split("\n")
                     if l.strip() and not set(l.strip()) <= set("-\\|/ █▒")]
            raise QbError("The install didn't finish (winget code %s): %s" % (p.returncode, (lines or ["no details"])[-1].strip()))
        self._say("qBittorrent is installed.")

    def _start(self):
        """qBittorrent is set up but not running: start it and let Seed the World reconnect with what it saved."""
        t = self.target(True)
        if not t["exe"]:
            raise QbError("qBittorrent isn't installed. Use Install, or Browse to show Seed the World where it is.")
        if not t["running"]:
            legal = ini_get(load_text(t["ini"]), "LegalNotice", "Accepted") == "true"
            self._say("Starting qBittorrent…", "" if legal else
                      "qBittorrent shows its legal notice the first time it starts. Read it and click I Agree.")
            start_detached([t["exe"]] + t["args"])
        self._say("Waiting for qBittorrent's Web UI…")
        if self._wait(lambda: self.e.error is None, 120, 1):
            self._say("Done: qBittorrent is running and connected.", "")
            return
        raise QbError("qBittorrent is running, but Seed the World still can't sign in to it. Use Set it up for me.")

    def _configure(self, want_vpn, pw="", replace=False):
        """Make qBittorrent's Web UI usable by Seed the World, changing as little as possible.

        A Web UI that is already on keeps its address, port and login: Seed the World connects to it as it is (no
        restart). Only a Web UI that is off, or has no login yet, or whose password the user asked to replace,
        means editing qBittorrent.ini, which needs qBittorrent closed and restarted once."""
        t = self.target(True)
        if not t["exe"]:
            raise QbError("qBittorrent isn't installed. Use Install, or Browse to show Seed the World where it is.")
        ver = exe_version(t["exe"])
        text = load_text(t["ini"])
        wu = qb_webui(text, ver)
        if pw and not wu["login"]:
            pw = ""  # nothing to check it against: a new password is made below
        if pw and not qb_password_check(pw, wu["hash"]):
            raise QbError("That isn't qBittorrent's current Web UI password. Try again, or tick "
                          "'I don't know it' to replace it.")
        if replace:
            pw = ""
        e = self.e
        if not replace and e.error is None and e.ticks > 0 and t["running"]:
            # Seed the World already talks to this qBittorrent: whatever its settings file looks like, nothing needs
            # changing, and qBittorrent is never restarted for nothing.
            self._say("Seed the World is already connected to qBittorrent (%s). Nothing in qBittorrent needs to change."
                      % getattr(e.src, "url", ""))
            bound = self._bind_vpn(e.src) if want_vpn else ""
            self._say("Done: connected to qBittorrent %s%s." % (ver, " · bound to %s" % bound if bound else ""), "")
            return
        keep = wu["login"] and not replace and bool(pw or wu["bypass"])
        if wu["enabled"] and wu["login"] and not replace and not keep:
            raise QbError("qBittorrent's Web UI already has a password. Enter it, or tick 'I don't know it' to replace it.")

        if wu["enabled"] and keep:  # nothing in qBittorrent needs to change
            url, user = wu["url"], wu["user"] if pw else ""
            self._say("qBittorrent's Web UI is already on (%s). Keeping its settings and login as they are." % url)
            if not t["running"]:
                self._launch(t, text)
        else:
            url, user, pw = self._rewrite(t, text, wu, pw, keep)
        qb = QBittorrent(url, user or None, pw or None)

        def up():
            try:
                qb.version()
                return True
            except QbError as x:
                if str(x) in (REJECTED_MSG, BANNED_MSG):
                    raise
                return False
        self._say("Connecting to qBittorrent's Web UI…")
        if not self._wait(up, 300, 1.5):
            raise QbError("qBittorrent is running, but its Web UI didn't answer on %s. If you changed its address "
                          "or port, use It's already set up." % url)
        ver = qb.version()
        bound = self._bind_vpn(qb) if want_vpn else ""
        if t["profile"]:
            self.e.cfg["qb_profile"] = t["profile"]
        self.e.use_qb(url, user, pw)
        self._say("Done: connected to qBittorrent %s%s." % (ver, " · bound to %s" % bound if bound else ""), "")

    def _launch(self, t, text):
        legal = ini_get(text, "LegalNotice", "Accepted") == "true"
        self._say("Starting qBittorrent…", "" if legal else
                  "qBittorrent shows its legal notice the first time it starts. Read it and click I Agree.")
        start_detached([t["exe"]] + t["args"])

    def _rewrite(self, t, text, wu, pw, keep):
        """Close qBittorrent, back up and edit its settings file, start it again. Returns (url, user, password)."""
        if t["running"]:
            self._say("Closing qBittorrent so its settings can be changed…")
            close_gracefully(t["running"])
            if not self._wait(lambda: not any(pid_alive(p) for p in t["running"]), 15, 0.5):
                self._say("Waiting for qBittorrent to quit…",
                          "qBittorrent didn't close by itself. Right-click its tray icon and choose Exit "
                          "(or File → Exit in its window). Seed the World carries on as soon as it's closed.")
                if not self._wait(lambda: not any(pid_alive(p) for p in t["running"]), 600, 1):
                    raise QbError("qBittorrent is still running. Quit it, then try again.")
            time.sleep(1.0)
            text = load_text(t["ini"])  # qBittorrent saves its settings as it quits
            wu = dict(qb_webui(text, wu["layout"]), hash=wu["hash"]) if keep else qb_webui(text, wu["layout"])
        ini = t["ini"]
        os.makedirs(os.path.dirname(ini), exist_ok=True)
        if text:
            bak = "%s.before-seedtheworld-%s.bak" % (ini, time.strftime("%Y%m%d-%H%M%S"))
            with open(bak, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            self._say("Backed up qBittorrent's settings to %s" % os.path.basename(bak))
        vals, done = {"Enabled": "true"}, []
        if wu["enabled"]:
            port = wu["port"]  # already in use by the user: keep address and port
        else:
            ports = [wu["port"], 8080] + list(range(8081, 8100))
            port = next((p for p in ports if p != self.e.args.port and port_free(p)), None)
            if not port:
                raise QbError("Every port from 8080 to 8099 is taken, so qBittorrent's Web UI has nowhere to listen.")
            vals["Port"] = str(port)
            if wu["address"] in ("", "*", "0.0.0.0", "::"):
                vals["Address"] = "127.0.0.1"  # was off: open it to this PC only
            done.append("turned on its Web UI on port %d" % port)
        user = wu["user"]
        if keep:
            done.append("kept its Web UI login")
        else:
            if not wu_get(text, "Username", wu["layout"]):
                user = "seedtheworld"
                vals["Username"] = user
            pw = secrets.token_urlsafe(24)
            vals["Password_PBKDF2"] = qb_password_hash(pw)
            done.append("set a new random Web UI password for user %s" % user)
        text = wu_set(text, vals, wu["layout"])
        tmp = ini + ".seedtheworld-tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, ini)
        self._say("Changed qBittorrent's settings: %s." % ", ".join(done))
        wu = qb_webui(text, wu["layout"])
        url, user = wu["url"], (user if pw else "")
        self.e.use_qb(url, user, pw)  # so the dashboard never retries the old login against the new settings
        self._launch(t, text)
        return url, user, pw

    def _bind_vpn(self, qb):
        try:
            prefs = qb.call("app/preferences")
            if prefs.get("current_network_interface"):
                return ""
            ups = {a["name"]: a for a in list_adapters() if a["up"]}
            ifs = qb.call("app/networkInterfaceList") or []
            vpn = next((i for i in ifs if i.get("name") in ups and is_vpn_adapter(ups[i["name"]])), None)
            if not vpn:
                return ""
            qb.post("app/setPreferences", {"json": json.dumps({"current_network_interface": vpn["value"],
                                                                "current_interface_address": ""})})
            self._say("Bound qBittorrent to your VPN adapter (%s): torrents only run through the VPN." % vpn["name"])
            return vpn["name"]
        except QbError as x:
            self._say("Couldn't bind qBittorrent to the VPN (%s). You can do it in Security." % x)
            return ""

    # -- Browse…
    def browse(self):
        if self.e.demo:
            return {"error": "the demo doesn't use qBittorrent"}
        if sys.platform != "win32":
            return {"error": "Browse needs Seed the World running on Windows"}
        if not _browse_lock.acquire(blocking=False):
            return {"error": "the Browse window is already open"}
        try:
            cur = self.target()["exe"]
            path = pick_file("Find qbittorrent.exe", os.path.dirname(cur) if cur else os.environ.get("ProgramFiles"))
        finally:
            _browse_lock.release()
        if not path:
            return {"cancelled": True}
        return self.use_exe(path)

    def use_exe(self, path):
        if not is_qb_exe(path):
            return {"error": "That isn't qBittorrent. Pick qbittorrent.exe."}
        self.e.cfg["qb_exe"] = path
        self.e.cfg.pop("qb_profile", None)
        self.e.save_cfg()
        self._procs = (0.0, [])
        self.e.emit("sys", msg="setup: using qBittorrent at %s" % path)
        return {"ok": True, "exe": path, "version": exe_version(path)}

    def connect_detected(self):
        """qBittorrent's Web UI is on with 'bypass for localhost': connect without a password."""
        t = self.target()
        text = load_text(t["ini"]) if t["exe"] else ""
        wu = qb_webui(text, exe_version(t["exe"]))
        if not wu["enabled"]:
            return {"error": "qBittorrent's Web UI is off. Use Set it up for me."}
        return self.e.plus.setup({"url": wu["url"], "user": "", "password": ""})


# --------------------------------------------------------------------------- places: passport, place of the day, Street View


def maps_url(kind, lat, lon, pano=None):
    """Google Maps URLs need no API key. Street View only opens within 50 m of a photo and is black anywhere else, so
    pano is what street_near() found."""
    at = urllib.parse.quote("%.6f,%.6f" % (lat, lon), safe="")
    if kind == "street":
        url = "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=" + at
        if pano and pano["road"]:      # only Google's own photos can be named in a link; the rest open by their exact spot
            url += "&pano=" + urllib.parse.quote(pano["id"], safe="")
        return url + ("&heading=%d" % pano["heading"] if pano and pano["heading"] is not None else "")
    return "https://www.google.com/maps/@?api=1&map_action=map&center=%s&zoom=%d&basemap=satellite" % (
        at, 5 if kind == "country" else 13)


# The lookup Google Maps itself does when it opens a Street View link, without an API key. The link always asks for 50 m;
# here the distance can be chosen. 2 = photographed by Google's cars, 10 = 360° photos other people uploaded.
SV_FIND = ("/maps/photometa/si/v1?hl=en&gl=us&pb=!1m4!1smaps_sv.tactile!11m2!2m1!1b1!2m4!1m2!3d%.6f"
           "!4d%.6f!2d%d!3m10!2m2!1sen!2sus!9m1!1e2!11m4!1m3!1e%d!2b1!3e2!4m3!1e1!1e2!1e6")
SV_ROAD, SV_USER = 2, 10
SV_NEAR, SV_MAX = 10, 75      # km: within this it's still the same area; farther than SV_MAX isn't "there" any more


class GoogleLine:
    """One connection to www.google.com for the few questions of a search, instead of a new one for each."""

    def __init__(self):
        self.c = None

    def get(self, path):
        for last in (False, True):
            try:
                if self.c is None:
                    self.c = http.client.HTTPSConnection("www.google.com", timeout=4)
                self.c.request("GET", path, headers={"User-Agent": "Mozilla/5.0"})
                r = self.c.getresponse()
                body = r.read(2 ** 20)
                if r.status != 200:
                    raise ValueError("Google answered HTTP %d" % r.status)
                return body.decode("utf-8", "replace")
            except (OSError, http.client.HTTPException) as e:      # a VPN drops a connection now and then: try once more
                self.close()
                if last:
                    raise OSError("can't reach Google: %s" % e)

    def close(self):
        if self.c:
            self.c.close()
            self.c = None


def street_find(line, lat, lon, km, kind):
    """A Street View photo of this kind within km of a point, or None. OSError or ValueError if Google can't be reached or
    answers something unexpected."""
    text = line.get(SV_FIND % (lat, lon, round(km * 1000), kind))
    if not text.startswith(")]}'"):
        raise ValueError("unexpected answer")
    d = json.loads(text[4:])
    try:
        if len(d[1]) < 2:
            return None
        pano = str(d[1][1][1])
    except (IndexError, TypeError, KeyError):
        if d and d[0] and d[0][0] == 5:      # "not found"
            return None
        raise ValueError("unexpected answer")
    at = re.search(r"\[null,null,(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)\](?:,\[[^\[\]]*\],\[(\d+(?:\.\d+)?))?", text)
    if not at or not re.fullmatch(r"[\w-]{8,80}", pano):
        raise ValueError("unexpected answer")
    la, lo = float(at[1]), float(at[2])
    return {"id": pano, "lat": la, "lon": lo, "km": round(haversine(lat, lon, la, lo), 2), "road": kind == SV_ROAD,
            "heading": round(float(at[3])) % 360 if at[3] else None}


def street_near(lat, lon):
    """The nearest road with Street View. Where Google's cars haven't been, the nearest 360° photo someone uploaded; None if
    there's nothing at all within SV_MAX km. The circle grows step by step, because in a big one Google picks a photo it
    likes and not the nearest."""
    line = GoogleLine()
    try:
        return _street_near(line, lat, lon)
    finally:
        line.close()


def _street_near(line, lat, lon):
    for kind, steps in ((SV_ROAD, (0.05, 0.3, 2, SV_NEAR)), (SV_USER, (0.3, 2, SV_NEAR)), (SV_ROAD, (30, SV_MAX)),
                        (SV_USER, (30, SV_MAX))):
        for km in steps:
            hit = street_find(line, lat, lon, km, kind)
            if hit:
                return hit
    return None


class Places:
    """The passport's Street View marks and a "place of the day": one city you've shared with, picked once a day."""

    def __init__(self, eng):
        self.e = eng
        self.path = None if eng.demo else os.path.join(data_dir(), "places.json")
        d = load_json(self.path, {}, keep=True) if self.path else {}
        self.days = d.get("days") or {}
        self.lock = threading.RLock()
        self.dirty = False
        self.tried = 0
        self.streets = {}
        if eng.demo:
            r = random.Random(11)
            for i, c in enumerate(r.sample(DEMO_CITIES, 9), 1):
                self.days[self.day(i)] = {"city": c[0], "region": c[1], "cc": c[2], "lat": c[3], "lon": c[4], "tzo": c[5] * 3600,
                                          "country": COUNTRIES.get(c[2], {}).get("n", c[2]), "tz": None, "shared": True,
                                          "seen": now() - i * DAY if i != 5 else None}

    def save(self):
        if not self.path or not self.dirty:
            return
        with self.lock:
            for k in sorted(self.days)[:-800]:
                self.days.pop(k)
            obj = {"days": dict(self.days)}
            self.dirty = False
        try:
            save_json(self.path, obj)
        except OSError:
            self.dirty = True
            raise

    @staticmethod
    def day(back=0):
        return (datetime.now() - timedelta(days=back)).strftime("%Y-%m-%d")

    def _cities(self):
        """Cities of real people you've met: home connections only (a VPN or server's city says nothing about them).
        Those you actually traded data with come first."""
        e, out = self.e, {}
        with e.lock:
            geos = dict(e.geo_cache)
            geos.update((ip, m["geo"]) for ip, m in e.ipmeta.items() if m.get("geo"))
            prof = {k: v[5] for k, v in e.plus.profiles.items()}
            live = {p["ip"] for p in e.peer_views("all") if p["tdl"] + p["tul"] > 0}
        for ip, g in geos.items():
            if self.e.home and g.get("city") and g["city"].lower() == str(self.e.home.get("city") or "").lower():
                continue     # you know your own city
            if g.get("status") != "success" or not g.get("city") or g.get("lat") is None or g.get("proxy") or \
                    g.get("hosting") or g.get("countryCode") not in COUNTRIES:
                continue
            k = (g["countryCode"], g["city"])
            shared = ip in live or prof.get(ip_hash(ip), 0) > 0
            if k not in out or (shared and not out[k]["shared"]):
                out[k] = {"city": g["city"], "cc": g["countryCode"], "region": g.get("regionName") or "",
                          "country": COUNTRIES[g["countryCode"]]["n"], "lat": g["lat"], "lon": g["lon"],
                          "tz": g.get("timezone"), "tzo": g.get("offset"), "shared": shared}
        return out

    def today(self):
        """Today's place, picked the first time it's asked for and then kept."""
        key = self.day()
        with self.lock:
            if key in self.days:
                return self.days[key]
            if now() - self.tried < 15:
                return None
            self.tried = now()
        cities = self._cities()
        with self.lock:
            if key in self.days:
                return self.days[key]
            recent = [self.days[d] for d in sorted(self.days)[-60:]]
            used = {(x["cc"], x["city"]) for x in recent}
            pool = [c for k, c in cities.items() if k not in used]
            pool = [c for c in pool if c["shared"]] or pool
            if not pool:
                return None
            r = random.Random(key)
            last = [x["cc"] for x in recent[-14:]]
            ccs = sorted({c["cc"] for c in pool})
            cc = r.choice([c for c in ccs if c not in last] or ccs)   # a different country most days
            pick = r.choice(sorted((c for c in pool if c["cc"] == cc), key=lambda c: c["city"]))
            self.days[key] = dict(pick, seen=None)
            self.dirty = True
            return self.days[key]

    def today_brief(self):
        p = self.days.get(self.day())
        return {"day": self.day(), "city": p["city"], "country": p["country"], "seen": bool(p["seen"]),
                "streak": self.streak()} if p else None

    def streak(self):
        """Days in a row you went to look, up to today (today only breaks it once it's over)."""
        n, back = 0, 0 if (self.days.get(self.day()) or {}).get("seen") else 1
        while (self.days.get(self.day(back)) or {}).get("seen"):
            n, back = n + 1, back + 1
        return n

    def view(self):
        p = self.today()
        e = self.e
        with e.lock:
            here = [x for x in e.peer_views("all") if p and x["cc"] == p["cc"] and x["city"] == p["city"]] if p else []
        d = None
        if p:
            d = dict(p, day=self.day(), now=len(here))
            if e.home:
                d["dist"] = round(haversine(e.home["lat"], e.home["lon"], p["lat"], p["lon"]))
        with self.lock:
            hist = [dict(self.days[k], day=k) for k in sorted(self.days, reverse=True) if k != self.day()][:30]
        with e.ach.lock:
            sights = sorted(e.ach.sets.get("sights", ()))
            regions = {cc: r for cc, r in e.ach.regions.items()}
            best = e.ach.vals.get("pod_streak") or 0
        stamps = []
        for cc, r in sorted(regions.items(), key=lambda x: x[1].get("n", 0)):
            c = r.get("conn") or {}
            stamps.append({"cc": cc, "n": r.get("n"), "t": r.get("t"), "city": c.get("city"), "region": c.get("region"),
                           "client": c.get("client"), "isp": c.get("isp"), "ip": c.get("ip"), "dist": c.get("dist"),
                           "lat": c.get("lat"), "lon": c.get("lon"), "torrent": r.get("torrent")})
        return {"today": d, "history": hist, "streak": self.streak(), "best": max(best, self.streak()), "sights": sights,
                "stamps": stamps, "land": land_pct(regions),
                "countries": [{"cc": cc, "n": c["n"], "ct": c.get("ct"), "km2": round(c.get("km2", 0)),
                               "lat": c["ly"], "lon": c["lx"]} for cc, c in COUNTRIES.items()]}

    def street(self, lat, lon):
        """street_near(), remembered while the app runs: roads don't move, and most looks are at the same few cities."""
        key = (round(lat, 4), round(lon, 4))
        if key not in self.streets:
            if len(self.streets) > 5000:
                self.streets.clear()
            self.streets[key] = street_near(lat, lon)
        return self.streets[key]

    def see(self, d):
        """Open Street View (or the satellite map) in the default browser and remember that you looked."""
        kind = d.get("kind") if d.get("kind") in ("street", "map", "country") else "street"
        try:
            lat, lon = float(d.get("lat")), float(d.get("lon"))
        except (TypeError, ValueError):
            return {"error": "No location known for this one."}
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):     # also refuses NaN
            return {"error": "No location known for this one."}
        snap, note = None, ""
        if kind == "street":
            try:
                snap = self.street(lat, lon)
                if snap:
                    lat, lon = snap["lat"], snap["lon"]
                else:
                    kind, note = "map", "Google has no street photos within %d km, so here it is from above." % SV_MAX
            except (OSError, ValueError):      # offline, or Google changed something: the plain link still often works
                note = "Couldn't check where the nearest street photos are. If the screen stays black, use From above."
        url = maps_url(kind, lat, lon, snap)
        opened = True
        if not os.environ.get("SEEDTHEWORLD_NO_OPEN"):         # tests don't need real browser tabs
            try:
                opened = webbrowser.open(url)
            except Exception:
                opened = False
        city, cc = str(d.get("city") or "")[:80], str(d.get("cc") or "").upper()[:2]
        streak = 0
        with self.lock:
            p = self.days.get(self.day())
            if d.get("pod") and p and not p.get("seen"):
                p["seen"] = round(now())
                self.dirty = True
            if d.get("pod"):
                streak = self.streak()
        if kind != "country" and cc in COUNTRIES:
            with self.e.lock:
                for ev in self.e.ach.on_sight(city, cc, streak):
                    self.e.emit(ev.pop("k"), **ev)
        return {"ok": True, "opened": bool(opened), "url": url, "streak": self.streak(), "kind": kind, "note": note,
                "km": snap["km"] if snap else None}


# --------------------------------------------------------------------------- web server


class DashboardServer(http.server.ThreadingHTTPServer):
    """On Windows, Python's default lets several programs listen on the same port, and whichever came first gets the
    visitors, even if it hangs. This one takes the port for itself, so a second copy gets an error instead."""
    daemon_threads = True
    request_queue_size = 128      # the default, 5, makes a busy PC refuse the dashboard's own requests
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)      # http.server's own version also looks up this PC's name, which hangs when DNS does
        self.server_name, self.server_port = self.server_address[:2]


class Handler(http.server.BaseHTTPRequestHandler):
    engine = None
    server_version = "SeedTheWorld/" + VERSION

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype, cache=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        try:
            text = json.dumps(obj, separators=(",", ":"), default=list, allow_nan=False)
        except ValueError:      # a browser can't read NaN or Infinity: the whole page would stand still
            text = json.dumps(json.loads(json.dumps(obj, default=list), parse_constant=lambda c: None), separators=(",", ":"))
        self._send(code, text.encode(), "application/json")

    def _host_ok(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost", "[::1]")  # blocks DNS-rebinding tricks

    def do_POST(self):
        # Writes (kill switch, bans) need: a local Host, a same-origin Origin if the browser sends one, our custom
        # header (a cross-site page can't add it without a CORS preflight, which we never answer) and JSON.
        org = self.headers.get("Origin")
        try:
            ours = not org or urllib.parse.urlsplit(org).hostname in ("127.0.0.1", "localhost", "::1")
            path = urllib.parse.urlsplit(self.path).path
        except ValueError:
            ours, path = False, ""
        if not ours or not self._host_ok() or self.headers.get("X-SwarmScope") != "1":
            return self._send(403, b"forbidden", "text/plain")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 4 * MiB:
                self.close_connection = True
                return self._json({"error": "that's too much text at once (4 MB is the limit)"}, 413)
            d = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
        except (ValueError, RecursionError):
            return self._json({"error": "bad json"}, 400)
        if not isinstance(d, dict):
            return self._json({"error": "bad json"}, 400)
        if path == "/api/plus":
            try:
                return self._json(self.engine.plus.post(d))
            except QbError as e:
                return self._json({"error": str(e)}, 502)
            except (TypeError, ValueError, KeyError, AttributeError, IndexError, OverflowError) as e:
                return self._json({"error": "bad request: %s" % e}, 400)
        if path != "/api/security":
            return self._send(404, b"not found", "text/plain")
        try:
            self._json(self.engine.security_action(d))
        except QbError as e:
            self._json({"error": str(e)}, 502)
        except (TypeError, ValueError, KeyError, AttributeError) as e:
            self._json({"error": "bad request: %s" % e}, 400)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        e = self.engine
        try:
            u = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(u.query)
        except ValueError:
            return self._send(404, b"not found", "text/plain")
        try:
            if u.path in ("/", "/index.html"):
                return self._file("index.html", "text/html; charset=utf-8")
            if u.path == "/world.json":
                return self._file("world.json", "application/json", cache=True)
            if u.path in ("/icon.png", "/favicon.ico"):
                return self._file("icon.png", "image/png", cache=True)
            if u.path == "/streetview.png":
                return self._file("streetview.png", "image/png", cache=True)
            if u.path == "/api/state":
                try:
                    since = int((q.get("since") or ["-1"])[0])
                except ValueError:
                    since = -1
                if self.headers.get("Sec-Fetch-Site"):      # a dashboard, not another copy asking if this port is taken
                    e.page_t = now()
                return self._json(e.state((q.get("sel") or [None])[0], since))
            if u.path == "/api/peer":
                d = e.peer_detail((q.get("h") or [""])[0], (q.get("k") or [""])[0])
                return self._json(d if d else {"gone": True})
            if u.path == "/api/plus":
                try:
                    return self._json(e.plus.get((q.get("part") or [""])[0], q))
                except QbError as x:
                    return self._json({"error": str(x)}, 502)
            if u.path in ("/plus.js", "/plus.css", "/seed.js", "/seed.css", "/look.js", "/update.js"):
                return self._file(u.path[1:], "text/javascript; charset=utf-8" if u.path.endswith("js") else
                                  "text/css; charset=utf-8")
            if u.path == "/api/achievements":
                return self._json(e.ach.full())
            if u.path == "/api/nerds":
                return self._json(e.nerds())
            if u.path == "/api/security":
                return self._json(e.security())
            self._send(404, b"not found", "text/plain")
        except ConnectionError:      # the window was closed before the answer was out
            pass
        except Exception as x:
            traceback.print_exc()
            self._json({"error": "internal error: %s" % x}, 500)

    kept = {}      # name: content, once keep_files() has run

    @classmethod
    def keep_files(cls):
        """The exe unpacks its files into Windows' temp folder, and cleaners may empty that while it sits in the tray for
        days. So it keeps the dashboard in memory."""
        try:
            for name in os.listdir(WEB):
                with open(os.path.join(WEB, name), "rb") as fh:
                    cls.kept[name] = fh.read()
        except OSError:
            pass      # then _file() reads it when it's asked for

    def _file(self, name, ctype, cache=False):
        body = self.kept.get(name)
        if body is None:
            try:
                with open(os.path.join(WEB, name), "rb") as fh:
                    body = fh.read()
            except OSError:
                return self._send(404, b"missing " + name.encode(), "text/plain")
        self._send(200, body, ctype, cache)


def parse_home(s):
    if not s:
        return None
    parts = [x.strip() for x in s.split(",")]
    try:
        lat, lon = float(parts[0]), float(parts[1])
    except (ValueError, IndexError):
        raise SystemExit('--home must look like: "52.37,4.90,Amsterdam NL"')
    name = ", ".join(parts[2:]) or "home"
    return {"lat": lat, "lon": lon, "name": name, "city": name.split(" ")[0]}


# --------------------------------------------------------------------------- updates
REPO = "0x9cf3/swarmscope"
UPD_EXE = "SeedTheWorld.exe"
UPD_FILE = "https://github.com/%s/releases/latest/download/update.json" % REPO      # every release has one
UPD_API = "https://api.github.com/repos/%s/releases/latest" % REPO      # 60 questions an hour per IP: a shared VPN uses that up
UPD_GET = "https://github.com/%s/releases/download/v%%s/%s" % (REPO, UPD_EXE)
UPD_HOSTS = ("github.com", "api.github.com", ".githubusercontent.com")
UPD_ENV = "SEEDTHEWORLD_UPDATED"      # set for the new version when the old one starts it: "old pid:old version"


class UpdError(Exception):
    pass


class UpdCancelled(Exception):
    pass


def ver_tuple(v):
    m = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", str(v).strip())
    return tuple(int(x) for x in m.groups()) if m else None


def upd_url_ok(url):
    u = urllib.parse.urlsplit(url)
    h = (u.hostname or "").lower()
    return u.scheme == "https" and any(h == x or x.startswith(".") and h.endswith(x) for x in UPD_HOSTS)


class _UpdRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not upd_url_ok(newurl):
            raise UpdError("GitHub sent the download somewhere else, so it was stopped.")
        return urllib.request.HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, headers, newurl)


def fetch_roots():
    """A new PC doesn't have every root certificate yet: Windows gets one the first time a Windows program needs it, and
    Python only sees what's already there. So let Windows' own curl say hello first."""
    curl = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
    for h in ("github.com", "api.github.com", "release-assets.githubusercontent.com"):
        try:
            subprocess.run([curl, "-sI", "--max-time", "8", "https://%s/" % h], capture_output=True, timeout=12, creationflags=NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass


def upd_open(url, headers=None, timeout=20):
    if not upd_url_ok(url):
        raise UpdError("That's not a GitHub address.")
    head = {"User-Agent": "SeedTheWorld/" + VERSION}
    head.update(headers or {})
    for last in (False, True):
        try:
            return urllib.request.build_opener(_UpdRedirect).open(urllib.request.Request(url, headers=head), timeout=timeout)
        except urllib.error.URLError as x:
            if last or not isinstance(x.reason, ssl.SSLCertVerificationError):
                raise
            fetch_roots()


def upd_latest():
    """The newest release: its version, download address, size and SHA-256."""
    try:
        with upd_open(UPD_FILE) as r:
            d = json.loads(r.read(65536).decode("utf-8"))
        v, size, sha = str(d["version"]), int(d["size"]), str(d["sha256"]).lower()
        if ver_tuple(v) and size > 0 and re.fullmatch("[0-9a-f]{64}", sha):
            v = "%d.%d.%d" % ver_tuple(v)
            return {"v": v, "url": UPD_GET % v, "size": size, "sha": sha}
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        pass      # an older release without that file, or it can't be read: ask GitHub's API
    with upd_open(UPD_API, {"Accept": "application/vnd.github+json"}) as r:
        d = json.loads(r.read(1 << 20).decode("utf-8"))
    v = ver_tuple(d.get("tag_name"))
    if not v:
        return None
    f = next((a for a in d.get("assets") or [] if a.get("name") == UPD_EXE), {})
    sha = str(f.get("digest") or "").lower()
    return {"v": "%d.%d.%d" % v, "url": f.get("browser_download_url"), "size": int(f.get("size") or 0),
            "sha": sha[7:] if re.fullmatch("sha256:[0-9a-f]{64}", sha) else None}


def upd_why(x):
    """What went wrong, for people."""
    if isinstance(x, (UpdError, QbError)):
        return str(x)
    if isinstance(x, urllib.error.HTTPError):
        return ("GitHub gets too many questions from your address right now. That's normal on a shared VPN server: try again "
                "later, or switch servers." if x.code in (403, 429) else "GitHub answered with error %d. Try again later." % x.code)
    if isinstance(x, OSError) and x.errno == 28:
        return "There's no space left on the disk."
    if isinstance(x, (OSError, http.client.HTTPException)):
        return "GitHub can't be reached (%s)." % (getattr(x, "reason", None) or x)
    return "%s: %s" % (type(x).__name__, x)


def patiently(fn, *a, secs=10, errors=PermissionError):
    """Windows and virus scanners hold on to a program's file for a moment after it was written or closed."""
    end = ticking() + secs
    while True:
        try:
            return fn(*a)
        except errors:
            if ticking() > end:
                raise
            time.sleep(0.25)


class Updater:
    """Looks for a newer release on GitHub. One click downloads it, checks it, puts it in this program's place and
    restarts into it. The old version only leaves once the new one is up, and comes back if that fails."""

    BUSY = ("download", "verify", "install", "restart")

    def __init__(self, eng):
        self.eng, self.lock = eng, threading.RLock()
        self.stage, self.err = "idle", None      # idle, download, verify, install, restart or error
        self.new = None                          # the newer release, if there is one
        self.checked, self.check_err, self.checking, self.next = 0, None, False, 0
        self.got, self.win, self.stop = 0, collections.deque(), threading.Event()
        self.came_from, self.told, self.srv = None, None, None

    def cfg(self):
        c = self.eng.cfg.get("updates")
        if not isinstance(c, dict):
            c = self.eng.cfg["updates"] = {}
        return c

    def start(self):
        if not self.eng.demo:
            threading.Thread(target=self._watch, daemon=True, name="updates").start()

    def _watch(self):
        time.sleep(4)
        self._sweep()
        while True:
            if self.cfg().get("auto", True) and now() >= self.next and self.stage not in self.BUSY:
                try:
                    self.check()
                except Exception:
                    traceback.print_exc()
                    self.next = now() + 3600
            n, tray = self.new, getattr(self.eng, "tray", None)
            if n and tray and self.told != n["v"] and self._ask() and now() - self.eng.page_t > 10:      # nobody's looking
                self.told = n["v"]
                try:
                    tray.icon.notify("Open the dashboard to update. It takes one click.", "Seed the World %s is out" % n["v"])
                except Exception:
                    pass
            time.sleep(5)

    @staticmethod
    def _sweep():
        """The version before this one, and downloads that never finished."""
        if not FROZEN:
            return
        d, name = os.path.split(sys.executable)
        for f in os.listdir(d):
            if re.fullmatch(re.escape(name) + r"\.(new|old|\d+\.old)", f):
                try:
                    patiently(os.remove, os.path.join(d, f), secs=30)
                except OSError:
                    pass

    def check(self):
        with self.lock:
            if self.checking or self.stage in self.BUSY:
                return
            self.checking = True
        n, err = None, None
        try:
            n = upd_latest()
        except Exception as x:
            err = upd_why(x)
        with self.lock:
            self.checking, self.check_err = False, err
            self.next = now() + (1800 if err else 6 * 3600)
            if err:
                return
            self.checked = now()
            if n and ver_tuple(n["v"]) > ver_tuple(VERSION) and n["size"]:
                fresh = not self.new or self.new["v"] != n["v"]
                self.new = n
                if self.stage == "error":
                    self.stage, self.err = "idle", None
            else:      # nothing newer, or the release is still being put together
                self.new, fresh = None, False
        if fresh:
            self.eng.emit("sys", msg="Seed the World %s is out (this is %s)" % (n["v"], VERSION))

    def _ask(self):
        """Not again within a day after LATER, unless there's an even newer one."""
        w = self.cfg().get("later") or {}
        return not (self.new and w.get("v") == self.new["v"] and 0 < (w.get("until") or 0) - now() < 2 * DAY)

    def view(self):
        with self.lock:
            n, t, w = self.new or {}, ticking(), self.win
            while len(w) > 2 and t - w[0][0] > 3:
                w.popleft()
            sp = (w[-1][1] - w[0][1]) / max(0.2, t - w[0][0]) if self.stage == "download" and len(w) > 1 else 0
            return {"now": VERSION, "new": n.get("v"), "size": n.get("size"), "stage": self.stage, "got": self.got, "speed": round(sp),
                    "eta": round((n.get("size", 0) - self.got) / sp, 1) if sp > 0 else None, "err": self.err,
                    "stopping": self.stop.is_set(), "checked": self.checked, "check_err": self.check_err, "checking": self.checking,
                    "auto": bool(self.cfg().get("auto", True)), "ask": bool(n) and self._ask(), "exe": FROZEN,
                    "demo": self.eng.demo, "from": self.came_from, "page": "https://github.com/%s/releases/latest" % REPO}

    def post(self, d):
        do = d.get("do")
        if self.eng.demo:
            return {"error": "The demo doesn't update itself."}
        if do == "check":
            self.check()
        elif do == "start":
            with self.lock:
                if self.stage in self.BUSY:
                    return self.view()
                if not FROZEN:
                    return {"error": "This copy runs from the source code. Get the new code with: git pull"}
                if not self.new:
                    return {"error": "You already have the newest version."}
                self.stage, self.err, self.got = "download", None, 0
                self.win.clear()
                self.stop.clear()
            threading.Thread(target=self._run, daemon=True, name="update").start()
        elif do == "cancel":
            if self.stage == "download":
                self.stop.set()
        elif do == "later":
            if self.new:
                self.cfg()["later"] = {"v": self.new["v"], "until": int(now()) + 86400}
                self.eng.save_cfg()
        elif do == "auto":
            self.cfg()["auto"] = bool(d.get("on"))
            self.next = 0
            self.eng.save_cfg()
        return self.view()

    def _run(self):
        n, exe = self.new, sys.executable
        part = exe + ".new"
        self.eng.emit("sys", msg="updating to Seed the World %s" % n["v"])
        try:
            self._download(n, part)
            self.stage = "verify"
            self._verify(n, part)
            self.stage = "install"
            self._swap(part, exe)
        except UpdCancelled:
            self.stage, self.got = "idle", 0
            self.stop.clear()
        except Exception as x:
            self.err = upd_why(x)
            self.stage = "error"
            self.eng.emit("err", msg="update: " + self.err)
        try:
            os.remove(part)
        except OSError:
            pass

    def _download(self, n, part):
        folder = os.path.dirname(part)
        if not n["sha"] or not n["url"]:
            raise UpdError("This release has no checksum, so it can't be checked. Nothing was changed.")
        if shutil.disk_usage(folder).free < n["size"] + (100 << 20):
            raise UpdError("There isn't enough space left on the disk for the update.")
        try:
            fh = open(part, "wb")
        except OSError as x:
            raise UpdError("Seed the World can't write to its own folder (%s): %s. Move %s to a folder of your own, like Documents, "
                           "and try again." % (folder, x.strerror or x, os.path.basename(sys.executable)))
        with fh:
            tries = 0
            while self.got < n["size"]:
                was, err = self.got, UpdError("GitHub closed the connection too early.")
                try:
                    with upd_open(n["url"], {"Range": "bytes=%d-" % was} if was else None) as r:
                        if was and not (r.status == 206 and (r.headers.get("Content-Range") or "").startswith("bytes %d-" % was)):
                            fh.seek(0)      # it starts from the beginning again
                            fh.truncate()
                            was = self.got = 0
                        while not self.stop.is_set():
                            b = r.read(65536)
                            if not b:
                                break
                            try:
                                fh.write(b)
                            except OSError as x:
                                raise UpdError(upd_why(x) if x.errno == 28 else "The download can't be saved: %s" % x)
                            with self.lock:
                                self.got += len(b)
                                self.win.append((ticking(), self.got))
                            if self.got > n["size"]:
                                raise UpdError("The download is bigger than it should be, so it was stopped. Nothing was changed.")
                except (OSError, http.client.HTTPException) as x:
                    err = x
                if self.stop.is_set():
                    raise UpdCancelled()
                if self.got < n["size"]:      # the connection broke: carry on from here
                    tries = 1 if self.got - was > (1 << 20) else tries + 1
                    if tries > 5:
                        raise err
                    self.stop.wait(min(2 ** tries, 15))
            fh.flush()
            os.fsync(fh.fileno())

    @staticmethod
    def _verify(n, part):
        h = hashlib.sha256()
        with open(part, "rb") as fh:
            top = fh.read(2)
            fh.seek(0)
            for b in iter(lambda: fh.read(1 << 20), b""):
                h.update(b)
        if os.path.getsize(part) != n["size"] or not hmac.compare_digest(h.hexdigest(), n["sha"]):
            raise UpdError("The download doesn't match its checksum, so it wasn't installed. Nothing was changed. Try again.")
        v = exe_version(part) if top == b"MZ" else ""
        if v != n["v"]:      # it would offer the same update forever
            raise UpdError("The download isn't version %s, so it wasn't installed. Nothing was changed." % n["v"])

    def _swap(self, part, exe):
        """Windows can't overwrite a running program, but it can rename it."""
        old = exe + ".old"
        if os.path.exists(old):
            try:
                os.remove(old)
            except OSError:
                old = "%s.%d.old" % (exe, now())
        patiently(os.rename, exe, old)
        try:
            patiently(os.rename, part, exe)
            self._hand_over(exe)
        except BaseException:
            if os.path.exists(exe):
                patiently(os.remove, exe, secs=20)
            patiently(os.rename, old, exe, secs=20)
            raise

    def _hand_over(self, exe):
        """Start the new version. It says it's up, and waits for this one to save and close before it opens anything."""
        ready = os.path.join(data_dir(), "update-ready")
        try:
            os.remove(ready)
        except OSError:
            pass
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEIPASS"))}
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"      # it unpacks its own files instead of using this one's
        env[UPD_ENV] = "%d:%s" % (os.getpid(), VERSION)
        argv = list(sys.argv[1:])
        if (now() - self.eng.page_t < 10 or not OPEN_IN_TAB and app_window_open()) and "--no-browser" not in argv:
            argv.append("--no-browser")      # the dashboard that's open reloads by itself
        p = start_detached([exe] + argv, env, "the new version")
        end = ticking() + 120      # a virus scanner can take its time with a new program
        while not os.path.exists(ready):
            if p.poll() is not None or ticking() > end:
                subprocess.run(["taskkill", "/pid", str(p.pid), "/t", "/f"], capture_output=True, creationflags=NO_WINDOW)
                raise UpdError("The new version didn't start, so you're still on %s. A virus scanner may have blocked it." % VERSION)
            time.sleep(0.1)
        self.stage = "restart"
        time.sleep(1.2)      # let the dashboard see it
        tray = getattr(self.eng, "tray", None)
        try:
            if tray:
                tray.quit()      # takes the icon away, then saves and quits
                time.sleep(5)
        except Exception:
            pass
        shut_down(self.eng, self.srv)

    def leave_note(self):
        """Written as the very last thing, so the new version knows what this one was doing."""
        save_json(os.path.join(data_dir(), "update-state.json"), {"t": now(), "ks": self.eng.ks.hand_over()})

    def landed(self, came_from):
        """The new version's side: carry on with what the old one was doing."""
        f = os.path.join(data_dir(), "update-state.json")
        d = load_json(f, {})
        for x in (f, os.path.join(data_dir(), "update-ready")):
            try:
                os.remove(x)
            except OSError:
                pass
        if not came_from:
            return
        self.came_from = came_from
        self.eng.emit("sys", msg="updated from %s to %s" % (came_from, VERSION))
        if isinstance(d, dict) and now() - (d.get("t") or 0) < 180:
            self.eng.ks.take_over(d.get("ks") or {})

    def say_landed(self, tray):
        time.sleep(8)
        if self.came_from and not self.eng.page_t:      # no dashboard is open to show it
            try:
                tray.icon.notify("It runs here in the tray. Click the globe icon to open the dashboard.", "Seed the World is now version " + VERSION)
            except Exception:
                pass


def updated_from():
    """If the updater started this copy: tell the old version that this one works, then wait until it has closed.
    Returns the old version."""
    m = re.fullmatch(r"(\d{1,10}):(\d+\.\d+\.\d+)", os.environ.pop(UPD_ENV, ""))
    os.environ.pop("PYINSTALLER_RESET_ENVIRONMENT", None)
    if not m:
        return None
    pid = int(m.group(1))
    if pid_alive(pid) and COUNTRIES and os.path.isfile(os.path.join(WEB, "index.html")):
        with open(os.path.join(data_dir(), "update-ready"), "w") as fh:
            fh.write(str(os.getpid()))
        end = ticking() + 40
        while pid_alive(pid) and ticking() < end:
            time.sleep(0.05)
    return m.group(2)


# --------------------------------------------------------------------------- desktop app (exe): tray, autostart, alerts
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def message_box(text, title="Seed the World"):
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
            return
        except Exception:
            pass
    print(text)


APP_BROWSERS = (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                r"BraveSoftware\Brave-Browser\Application\brave.exe")
OPEN_IN_TAB = False   # --browser: plain browser tab instead of the app window


def open_dashboard(url):
    """Opens the dashboard in its own window (Edge or Chrome "app mode": no tabs or address bar, its own taskbar
    icon, remembers its size). Falls back to a normal browser tab."""
    if sys.platform == "win32" and not OPEN_IN_TAB:
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for rel in APP_BROWSERS:
            for root in filter(None, roots):
                exe = os.path.join(root, rel)
                if os.path.isfile(exe):
                    try:
                        # its own browser profile, so the window remembers its size and stays apart from your tabs
                        prof = os.path.join(data_dir(), "window")
                        subprocess.Popen([exe, "--app=" + url, "--user-data-dir=" + prof, "--no-first-run",
                                          "--no-default-browser-check", "--window-size=1600,960"],
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        return
                    except OSError:
                        pass
    webbrowser.open(url)


def app_window_open():
    """True while the dashboard's own window is open. Edge/Chrome keep a locked 'lockfile' in its profile folder."""
    lf = os.path.join(data_dir(), "window", "lockfile")
    if not os.path.exists(lf):
        return False
    try:
        with open(lf, "rb"):
            return False  # left over from a closed window
    except OSError:
        return True


def backup_old_data():
    """Before the first run under the new name, keep a copy of what SwarmScope saved."""
    d, b = data_dir(), os.path.join(data_dir(), "backup-before-3.0")
    if os.path.exists(b) or not os.path.exists(os.path.join(d, "achievements.json")):
        return
    try:
        os.makedirs(b)
        for n in ("achievements.json", "config.json", "plus.json", "peer-profiles.json"):
            if os.path.exists(os.path.join(d, n)):
                shutil.copy2(os.path.join(d, n), b)
    except OSError:
        pass


def already_running(port):
    """The version of the dashboard that already answers on this port ("" if none does)."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/state" % port, timeout=2) as r:
            return str(json.loads(r.read().decode("utf-8")).get("version") or "")
    except Exception:
        return ""


RUN_NAME, OLD_RUN_NAME = "Seed the World", "SwarmScope"


def autostart_get(name=RUN_NAME):
    """The command Windows starts with, or None."""
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return str(winreg.QueryValueEx(k, name)[0]) or None
    except OSError:
        return None


def autostart_fix():
    """Start with Windows is on for a copy that has been moved, replaced or deleted since: point it at this one."""
    cmd = autostart_get()
    m = re.match(r'"([^"]+)"', cmd or "")
    if autostart_get(OLD_RUN_NAME) or m and not os.path.exists(m.group(1)):
        autostart_set(True)


def autostart_set(on):
    """Start with Windows: adds or removes this exe in the current user's Run key (no admin needed)."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, '"%s" --no-browser' % sys.executable)
        for name in (OLD_RUN_NAME,) if on else (RUN_NAME, OLD_RUN_NAME):
            try:
                winreg.DeleteValue(k, name)
            except OSError:
                pass


class Tray:
    """System tray icon: open the dashboard, start with Windows, quit. Also pops Windows notifications when the
    kill switch trips or the VPN comes back, since nobody watches a dashboard all day."""

    def __init__(self, url, eng, srv):
        import pystray
        from PIL import Image
        self.url, self.eng, self.srv, self.ps = url, eng, srv, pystray
        img = Image.open(os.path.join(WEB, "icon.png"))
        M = pystray.MenuItem
        self.icon = pystray.Icon("SeedTheWorld", img, "Seed the World " + VERSION, menu=pystray.Menu(
            M("Open dashboard", self.open, default=True),
            M("Start with Windows", self.toggle_autostart, checked=lambda _: bool(autostart_get())),
            pystray.Menu.SEPARATOR,
            M("Quit Seed the World", self.quit)))
        self.last_note = 0
        self.stopped = False

    def watch_window(self):
        """The first time the dashboard window is closed, say that Seed the World is still running: otherwise it looks
        like it quit (nothing on screen, and the tray icon is often hidden under the ^ arrow)."""
        was = False
        while not self.stopped:
            time.sleep(2)
            if OPEN_IN_TAB or self.eng.cfg.get("tray_hint_shown"):
                return
            is_open = app_window_open()
            if was and not is_open:
                try:
                    self.icon.notify("It keeps watching from the tray (by the clock, under the ^ arrow). Right-click "
                                     "the globe icon to open the dashboard again or to quit.",
                                     "Seed the World is still running")
                    self.eng.cfg["tray_hint_shown"] = True
                    self.eng.save_cfg()
                    self.eng.emit("sys", msg="window closed: Seed the World keeps running in the tray")
                except Exception:
                    pass
            was = is_open

    def open(self, *_):
        open_dashboard(self.url)

    def toggle_autostart(self, *_):
        try:
            autostart_set(not autostart_get())
        except OSError as e:
            message_box("Couldn't change the startup setting: %s" % e)

    def on_event(self, kind, e):
        msg = str(e.get("msg") or "")
        important = e.get("level") == "alert" or msg.startswith("VPN back")  # not arm/disarm clicks
        if kind != "ks" or not important or now() - self.last_note < 5:
            return
        self.last_note = now()
        try:
            self.icon.notify(msg, "Seed the World kill switch")
        except Exception:
            pass

    def quit(self, *_):
        self.stopped = True
        self.icon.stop()      # run() returns, and main() saves and quits

    def run(self):
        threading.Thread(target=self.watch_window, daemon=True, name="window-watch").start()
        self.icon.run()


def _fix_console():
    """The log uses symbols (─ ★ →). Before Python 3.15, Windows output that's redirected to a file or pipe is
    cp1252 and would crash on them; with no console at all (pythonw, a windowed exe) stdout is None."""
    for name in ("stdout", "stderr"):
        st = getattr(sys, name)
        if st is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
            continue
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def stuck_copies():
    """Names of the other Seed the World / SwarmScope programs that are running (not this one or its launcher)."""
    mine = {os.getpid(), os.getppid()}
    return sorted({n for n, pid in running() if n.lower() in ("seedtheworld.exe", "swarmscope.exe") and pid not in mine})


def shut_down(eng, srv):
    """Save and really quit. A normal exit would first wait for every queued ping and name lookup, which can take many
    minutes: the app looks closed but still holds its port, and the next copy you open can't work."""
    stop = threading.Timer(10, os._exit, (0,))      # whatever happens below, be gone in 10 seconds
    stop.daemon = True
    stop.start()
    try:
        srv.server_close()
        eng.save(True)      # first: qBittorrent may take its time below
        eng.save_cfg()
        if eng.upd.stage == "restart":
            eng.upd.leave_note()
        elif eng.plus.alt_by_us is True:
            eng.plus._slow(False)      # nobody would switch it back after we're gone
            eng.plus.save(light=True)
    except QbError:
        pass      # the next start switches it back
    finally:
        os._exit(0)


def main():
    _fix_console()
    ap = argparse.ArgumentParser(description="Seed the World: live qBittorrent swarm command center.")
    ap.add_argument("--qb", default=os.environ.get("QBIT_URL", "http://127.0.0.1:8080"), help="qBittorrent Web UI URL")
    ap.add_argument("--user", default=os.environ.get("QBIT_USER"), help="Web UI username")
    ap.add_argument("--password", default=os.environ.get("QBIT_PASSWORD"), help="Web UI password")
    ap.add_argument("--qb-profile", help="qBittorrent's profile folder, if you start qBittorrent with --profile")
    ap.add_argument("--port", type=int, default=8765, help="port for the dashboard (default 8765)")
    ap.add_argument("--home", help='your location for distances, e.g. "52.37,4.90,Amsterdam NL" (remembered)')
    ap.add_argument("--no-geo", action="store_true", help="don't send peer IPs to ip-api.com (no city/ISP data)")
    ap.add_argument("--no-ping", action="store_true", help="don't ping peers")
    ap.add_argument("--demo", action="store_true", help="simulated swarm, no qBittorrent needed")
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser")
    ap.add_argument("--quiet", action="store_true", help="don't print the live connection log in this window")
    ap.add_argument("--tray", action="store_true", help="run in the system tray (the default for SeedTheWorld.exe)")
    ap.add_argument("--browser", action="store_true", help="open the dashboard in a normal browser tab, not its own window")
    args = ap.parse_args()
    global OPEN_IN_TAB
    OPEN_IN_TAB = args.browser
    use_tray = args.tray or FROZEN
    if use_tray:
        args.quiet = True
    load_countries()
    if FROZEN:
        Handler.keep_files()
    came_from = updated_from()
    ver = already_running(args.port)
    if ver and args.demo:            # the demo never gets in the way of the real one: it takes the next free port
        args.port = next((p for p in range(args.port + 1, args.port + 40) if port_free(p)), args.port)
        ver = ""
    if ver and ver != VERSION:
        # another version is still in the tray: opening its dashboard would look like the update didn't work
        msg = ("%s %s is still running, so this version can't start yet.\n\nRight-click its globe icon in the system tray "
               "(by the clock, under the ^ arrow), choose Quit, then start Seed the World again." % (
                   "SwarmScope" if ver.startswith(("1.", "2.")) else "Seed the World", ver))
        if use_tray:
            message_box(msg)
            return
        raise SystemExit(msg)
    if ver:
        # double-clicked again: just bring up the dashboard that's already running
        if not args.no_browser:
            open_dashboard("http://127.0.0.1:%d/" % args.port)
        return

    home = parse_home(args.home)
    args.cfg, args.cfg_path = {}, None
    if args.demo:
        home = home or {"lat": 52.37, "lon": 4.90, "name": "Amsterdam NL", "city": "Amsterdam"}
    else:
        backup_old_data()
        if FROZEN:
            try:
                autostart_fix()
            except OSError:
                pass
        args.cfg_path = os.path.join(data_dir(), "config.json")
        args.cfg = load_json(args.cfg_path, {}, keep=True)
        if home:
            args.cfg["home"] = home
        if args.qb_profile:
            args.cfg["qb_profile"] = os.path.abspath(args.qb_profile)
        if home or args.qb_profile:
            save_json(args.cfg_path, args.cfg)
        home = home or args.cfg.get("home")
        qc = args.cfg.get("qb") or {}
        if qc.get("url") and not os.environ.get("QBIT_URL") and args.qb == "http://127.0.0.1:8080":
            args.qb = qc["url"]
        if qc.get("user") and not args.user:
            args.user = qc["user"]
            args.password = args.password or unseal(qc.get("pw_s") or "") or None
    args.home_obj = home
    if not args.quiet:
        enable_vt()
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        print(GRN + BOLD + BANNER + RST)

    src = DemoWorld() if args.demo else QBittorrent(args.qb, args.user, args.password)
    bind = lambda: DashboardServer(("127.0.0.1", args.port), Handler)
    try:      # the port first: a copy that can't have it must not touch the saved files either
        srv = patiently(bind, errors=OSError, secs=20) if came_from else bind()      # the old version only just left it
    except OSError as e:
        stuck = stuck_copies()
        msg = ("Another copy of Seed the World or SwarmScope is still open, but it isn't answering.\n\nPress Ctrl+Shift+Esc "
               "to open Task Manager, end every %s, then start Seed the World again." % " and ".join(stuck)) if stuck else (
               "Seed the World can't use port %d: another program is using it (%s).\n\n"
               "Close that program, or start Seed the World with --port and a different number." % (args.port, e))
        if use_tray:
            message_box(msg)
            return
        raise SystemExit(msg)
    eng = Engine(src, args)
    eng.upd.srv = srv
    if not args.demo:
        eng.upd.landed(came_from)
        eng.upd.start()
    Handler.engine = eng
    threading.Thread(target=eng.run, daemon=True, name="engine").start()
    threading.Thread(target=eng.geo_worker, daemon=True, name="geo").start()
    url = "http://127.0.0.1:%d/" % args.port
    print("%s  Seed the World %s%s  dashboard %s%s%s  ·  %s  ·  Ctrl+C to stop%s" % (
        DIM, WHT, VERSION, CYN, url, DIM, "demo swarm" if args.demo else "qBittorrent " + args.qb, RST))
    if not args.demo and not args.no_geo:
        print(DIM + "  Peer IPs are looked up on ip-api.com for city/ISP data (cached 30 days). --no-geo turns that off."
              + RST)
    print(DRK + "  " + "─" * 100 + RST)
    if not args.no_browser:
        threading.Timer(0.8, lambda: open_dashboard(url)).start()
    if use_tray:
        try:
            tray = Tray(url, eng, srv)
        except Exception as e:  # pystray/Pillow missing when run as a script: carry on without a tray
            print("no tray icon (%s): pip install pystray pillow" % e)
        else:
            eng.tray = tray
            threading.Thread(target=srv.serve_forever, daemon=True, name="http").start()
            threading.Thread(target=eng.upd.say_landed, args=(tray,), daemon=True).start()
            tray.run()
            shut_down(eng, srv)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n" + DIM + "saving…" + RST)
        shut_down(eng, srv)
    except OSError:      # an update closes it from its own thread, which is still saving and ends the program after
        time.sleep(15)


if __name__ == "__main__":
    main()
