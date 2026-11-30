"""A fake device for offline runs: answers the Adb calls the runner makes and prints the logcat lines a GD SDK game
with Metica on in Remote Config would. Plus fakes for the proxy, Game Probe and the traffic capture."""

from __future__ import annotations

import pathlib
import queue
import threading
import time
from datetime import datetime

PKG = "com.kkz.animal.skincare.games"
GAME = f"{PKG}/com.unity3d.player.UnityPlayerActivity"
AD = f"{PKG}/com.applovin.adview.AppLovinFullscreenActivity"
OTHER_PID = 9999
REVENUE_NAME = {"banner": "Banner", "interstitial": "Interstitial", "rewarded": "Rewarded", "mrec": "MRec"}
APPLOVIN_NAME = {"interstitial": "Interstitial", "rewarded": "Rewarded", "banner": "Banner", "mrec": "MRec"}
PLACEMENT = {"interstitial": "level_end", "rewarded": "booster_no_coin", "banner": "gameplay", "mrec": "level_end"}
TAPS = {(10, 10): "interstitial", (20, 20): "rewarded", (30, 30): "mrec", (40, 40): "banner"}


def stamp_of(now: datetime) -> str:
    return now.strftime("%m-%d %H:%M:%S.") + f"{now.microsecond // 1000:03d}"


class FakeStream:
    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.done = False

    @property
    def stdout(self):
        return self

    def __iter__(self):
        return self

    def __next__(self):
        item = self.q.get()
        if item is None:
            raise StopIteration
        return item + "\n"

    def terminate(self):
        if not self.done:
            self.done = True
            self.q.put(None)

    kill = terminate

    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0 if self.done else None


class FakeAdb:
    def __init__(self, *, remote_config_metica=True, hook=False, no_fill=None, user_id_in_log=True,
                 applovin_main_first=1, bracket_pref=True, max_revenue_logs=True, privacy=False):
        self.package = PKG
        self.serial = "FAKE01"
        self.path = "adb"
        self.dl = object()
        self.props: dict[str, str] = {}
        self.settings: dict[str, str] = {"stay_on_while_plugged_in": "0"}
        self.calls: list[tuple] = []
        self.streams: list[FakeStream] = []
        self.remote_config_metica = remote_config_metica
        self.hook = hook
        self.no_fill = dict(no_fill or {})
        self.user_id_in_log = user_id_in_log
        self.bracket_pref = bracket_pref
        self.max_revenue_logs = max_revenue_logs
        self.remote_saved = False
        self.remote_blocked = False
        self.applovin_blocked = False
        self.pending_remote = False
        self.sessions = 0
        self.pid = None
        self.next_pid = 1000
        self.metica_main = False
        self.ad_up = None
        self.backgrounded = False
        self.revenue_n = 0
        self.revenue_log: list[dict] = []
        self.on_tap = None
        self.tz = time.strftime("%z")
        self.privacy = privacy           # the game shows a privacy panel after pm clear; the SDK waits for it
        self.privacy_open = False
        self.privacy_accepts = 0
        self.privacy_hangs = 0           # how many cleared launches hang on the panel (Accept does nothing)
        self.hung = False

    # -- log output --
    def line(self, tag, msg, level="I", pid=None, now=None):
        now = now or datetime.now()
        p = pid if pid is not None else self.pid
        raw = f"{stamp_of(now)}  {p:>5}  {p:>5} {level} {tag:<8}: {msg}"
        for s in list(self.streams):
            if not s.done:
                s.q.put(raw)

    def main_line(self, net, pref):
        return f"[SDK] Using {net} as main AdNetwork" + (f" ({pref})" if self.bracket_pref else "")

    # -- Adb surface --
    def ensure_connected(self):
        pass

    def is_installed(self):
        return True

    def install(self, apk):
        self.calls.append(("install", apk))

    def app_version(self):
        return "1.0.3", "13"

    def device_info(self):
        return {"serial": self.serial, "manufacturer": "vivo", "model": "V2111", "android": "12",
                "sdk": "31", "tz_offset": self.tz, "timezone": "Asia/Karachi"}

    def clock_offset(self):
        return 0.0

    def stay_on(self):
        old = self.settings["stay_on_while_plugged_in"]
        self.settings["stay_on_while_plugged_in"] = "7"
        return old

    def restore_stay_on(self, old):
        self.settings["stay_on_while_plugged_in"] = old

    def getprop(self, name):
        return self.props.get(name, "")

    def setprop(self, name, value):
        self.props[name] = value
        self.calls.append(("setprop", name, value))

    def force_stop(self):
        self.pid = None
        self.ad_up = None

    def logcat_clear(self):
        pass

    def logcat_buffer(self, size="16M"):
        self.calls.append(("logcat_buffer", size))
        return True

    def logcat_stream(self):
        s = FakeStream()
        self.streams.append(s)
        return s

    def launch(self):
        self.force_stop()
        self.calls.append(("launch",))
        self._boot()

    def clear_data(self):
        self.remote_saved = False
        self.sessions = 0
        self.privacy_open = self.privacy

    def accept_privacy(self):
        """Game Probe tapped Accept on the privacy panel: the GD SDK starts."""
        if self.hung:                      # this launch hung before the panel answers: Accept does nothing
            return
        if self.privacy_open and self.pid:
            self.privacy_open = False
            self.privacy_accepts += 1
            self.line("Monetization", "[SDK] On Privacy Policy panel accepted.")
            self._start_sdk()

    def launch_clean(self):
        self.hung = self.privacy and self.privacy_hangs > 0     # this launch hangs on its panel
        if self.hung:
            self.privacy_hangs -= 1
        self.force_stop()
        self.calls.append(("launch_clean",))
        self.clear_data()
        self._boot()

    def bring_to_front(self):
        if self.backgrounded:
            self.backgrounded = False
            if not self.metica_main:
                self.ad_up = "app_open"
                self.line("Monetization", "[Admob] Appopen Showed")

    def home(self):
        self.backgrounded = True

    def back(self):
        self.ad_up = None

    def tap(self, x, y):
        self.calls.append(("tap", x, y))
        if self.on_tap:
            self.on_tap(x, y)
        fmt = TAPS.get((int(x), int(y)))
        if fmt:
            self.show(fmt)

    def broadcast(self, action, extras):
        self.calls.append(("broadcast", extras.get("cmd")))
        if not self.hook:
            return ""
        cmd = extras.get("cmd", "")
        self.line("Monetization", f"[QA] {cmd}")
        if cmd.startswith("show_"):
            self.show(cmd[len("show_"):])
        return "Broadcast completed: result=0"

    def app_pids(self):
        return {str(self.pid)} if self.pid else set()

    def main_pid(self):
        return str(self.pid) if self.pid else ""

    def crashed(self):
        return False

    def resumed_activity(self):
        return AD if self.ad_up else GAME

    def launcher_activity(self):
        return GAME

    # -- the game --
    def fetch_remote(self):
        """Firebase Remote Config answered: the switch is saved for the next launch."""
        if self.remote_config_metica and self.pid:
            self.line("Monetization", "[SDK] Remote Switch saved: Metica as pref")
            self.remote_saved = True

    def on_unblock(self):
        if self.pending_remote:
            self.pending_remote = False
            self.fetch_remote()

    def _boot(self):
        self.pid = self.next_pid
        self.next_pid += 1
        self.sessions += 1
        self.metica_main = self.remote_saved
        # another app logs the opposite: catches checks that don't filter by process
        self.line("Monetization", "[SDK] Session Count : 1", "W", pid=OTHER_PID)
        self.line("Monetization", self.main_line("Metica", "Metica"), "W", pid=OTHER_PID)
        self.line("Unity", "Initializing GDMonetization v6.2.1")
        self.line("Unity", "Initializing Metica SDK v2.45.6")
        if self.hook:
            self.line("Monetization", "[QA] Hook ready v1")
        self.line("Monetization", f"[SDK] Session Count : {self.sessions}", "W")
        if self.privacy_open:
            return
        self._start_sdk()

    def _start_sdk(self):
        if self.metica_main:
            self.line("Monetization", self.main_line("Metica", "Metica"), "W")
            uid = self.props.get("debug.metica.test_user_id")
            if uid and self.user_id_in_log:
                self.line("MeticaSdk", f"MeticaInitConfig userId={uid}")
            self.show("banner")
        else:
            self.line("Monetization", self.main_line("AppLovin", "Unassigned"), "W")
            self.line("Monetization", "[Admob] Successfully initialized")
            self.line("Monetization", "[Admob] Banner ad loaded")
            if not self.applovin_blocked:
                self.line("Monetization", "[Applovin] BANNER IS SHOWING")
                self.line("AppLovinSdk", '[MaxUnityAdManager] Showing BANNER with ad unit id "624e5a5af1b08836"')
        if self.remote_blocked:
            self.pending_remote = True
        else:
            self.fetch_remote()
        self.line("YandexAds", "[Integration] MISSING ADAPTERS: mintegral", "E")

    def show(self, fmt):
        if self.no_fill.get(fmt, 0) > 0:
            self.no_fill[fmt] -= 1
            self.line("Monetization", f"[{fmt}] failed to load: No Fill", "W")
            return
        if not self.metica_main:
            if fmt == "app_open":
                self.line("Monetization", "[Admob] Appopen Showed")
                self.ad_up = "app_open"
            elif self.applovin_blocked:
                return
            elif fmt == "mrec":
                self.line("AppLovinSdk", '[MaxUnityAdManager] Showing MREC with ad unit id "mrec01"')
                if self.max_revenue_logs:
                    self.line("Unity", f"[AppLovin MAX] Invoking event: OnMRecAdRevenuePaidEvent. Params: {{placement: {PLACEMENT[fmt]}}}")
            elif fmt in ("interstitial", "rewarded"):
                if self.max_revenue_logs:
                    self.line("Unity", f"[AppLovin MAX] Invoking event: On{APPLOVIN_NAME[fmt]}AdRevenuePaidEvent. "
                                       f"Params: {{adUnitId: u1, placement: {PLACEMENT[fmt]}, revenue: 0.001}}")
                self.ad_up = fmt
            return
        if fmt not in REVENUE_NAME:
            return
        self.revenue_n += 1
        amount = f"0.00{self.revenue_n:02d}55222"
        now = datetime.now()
        self.line("Monetization", f"[Metica] {REVENUE_NAME[fmt]} revenue paid - AdUnit: unit_{fmt}, "
                                  f"Revenue: {amount}, Network: APPLOVIN_EXCHANGE, Placement: {PLACEMENT[fmt]}", now=now)
        self.revenue_log.append({"fmt": fmt, "amount": amount, "at": now})
        if fmt == "interstitial":
            self.line("Unity", f"[MeticaAnalytics] LogImpressionEvent: {amount}, Interstitial, unit_interstitial, "
                               "APPLOVIN_EXCHANGE")
        if fmt in ("interstitial", "rewarded"):
            self.ad_up = fmt


class FakeProxy:
    def __init__(self, adb: FakeAdb):
        self.adb = adb
        self.blocked: list[str] = []
        self.routed = False
        self.history: list[list[str]] = []

    def start(self):
        return self

    def route(self, adb):
        self.routed = True
        self.adb.calls.append(("route",))

    def unroute(self):
        if self.routed:
            self.adb.calls.append(("unroute",))
        self.routed = False

    def block(self, hosts):
        self.blocked = list(hosts)
        self.history.append(list(hosts))
        self.adb.remote_blocked = any("remoteconfig" in h for h in hosts)
        self.adb.applovin_blocked = "applovin.com" in hosts
        if not self.adb.remote_blocked:
            self.adb.on_unblock()

    def refused_count(self, part):
        return sum(1 for hs in self.history for h in hs if part in h)

    def stop(self):
        self.unroute()


class FakePlayer:
    """Game Probe: shows every ad it was asked for, a little apart, like Claude would."""
    kind = "probe"

    def __init__(self, adb: FakeAdb):
        self.adb = adb
        self.runs: list[tuple] = []
        self.thread = None
        self.t0 = time.time()
        self.stopped = 0

    def start(self, key, goals, admap_text, minutes, template=None):
        self.runs.append((key, [(g.fmt, g.count) for g in goals], admap_text))
        self.t0 = time.time()

        def play():
            if key.startswith("privacy_"):
                time.sleep(0.05)
                self.adb.accept_privacy()
                return
            for g in goals:
                for _ in range(g.count):
                    time.sleep(0.03)
                    self.adb.show(g.fmt)
                    self.adb.back()
        self.thread = threading.Thread(target=play, daemon=True)
        self.thread.start()

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def error(self):
        return ""

    def stop(self, grace=0):
        self.stopped += 1

    def actions(self):
        return [{"t": 0.0, "cmd": "note", "text": "Interstitial after Level 1 complete"}]

    def started_at(self):
        return self.t0


class FakeTraffic:
    """gd-analytics-autopilot's test copy + traffic reader: HAR entries for each Metica revenue the game paid."""

    def __init__(self, adb: FakeAdb, drop=(), status=200):
        self.adb = adb
        self.drop = set(drop)
        self.status = status
        self.prepare_note = "new copy installed, data starts empty"
        self.routed = False
        self.started = False

    def check(self):
        pass

    def prepare(self):
        self.adb.clear_data()
        self.adb.revenue_log.clear()

    def start(self):
        self.started = True

    def route(self):
        self.routed = True

    def unroute(self):
        self.routed = False

    def stop(self):
        self.started = False

    def entries(self):
        out = []
        for r in self.adb.revenue_log:
            if r["fmt"] in self.drop:
                continue
            at = r["at"]
            created = at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{at.microsecond // 1000:03d}Z{self.adb.tz}"
            body = (f"package_name={PKG}&revenue={r['amount']}&currency=USD&ad_revenue_network=APPLOVIN_EXCHANGE"
                    f"&ad_revenue_unit=unit_{r['fmt']}&created_at={created}")
            out.append({"startedDateTime": datetime.fromtimestamp(at.timestamp() + 0.4).astimezone().isoformat(),
                        "request": {"method": "POST", "url": "https://app.adjust.com/ad_revenue",
                                    "postData": {"mimeType": "application/x-www-form-urlencoded", "text": body}},
                        "response": {"status": self.status, "content": {"text": '{"message":"Ad revenue tracked"}'}}})
        return out


class FakeCamera:
    """Answers like the Logcat Camera, and enforces what the real window would: rows must be from the
    selected process and contain the search text."""

    url = "http://127.0.0.1:8686"

    def __init__(self, adb=None, fail=None):
        from metica_qa.camera_client import PNG_MAGIC
        self.png = PNG_MAGIC + b"fake"
        self.adb = adb
        self.fail = dict(fail or {})       # command -> message, raised once
        self.calls = []
        self.search = ""
        self.pid = 0
        self.info = {"ok": True, "packageVersion": "1.4.7", "verifiedVersion": "1.4.7", "unityVersion": "2022.3.40f1",
                     "platform": "WindowsEditor", "editorPid": 4242, "adbPath": "", "pixelsPerPoint": 1.25,
                     "missing": []}

    def _maybe_fail(self, cmd):
        from metica_qa.camera_client import CameraError
        if cmd in self.fail:
            raise CameraError(f"Logcat Camera {cmd}: {self.fail.pop(cmd)}")

    def probe(self):
        self.calls.append(("probe",))
        self._maybe_fail("probe")
        return self.info

    def show(self):
        self.calls.append(("show",))
        return {"docked": False}

    def set_device(self, serial):
        self.calls.append(("setDevice", serial))
        return {"device": f"vivo V2111 (id: {serial})", "changed": ["priority Info -> Verbose"]}

    def select_process(self, package, pid, timeout=10):
        self.calls.append(("selectProcess", package, int(pid)))
        self._maybe_fail("selectProcess")
        assert self.adb is None or str(pid) == self.adb.main_pid(), "selected a stale pid"
        self.pid = int(pid)
        return {"processId": int(pid), "process": package}

    def set_filter(self, text):
        self.calls.append(("setFilter", text))
        self.search = text
        return {"filter": text}

    def highlight(self, rows, timeout=20):
        from metica_qa.camera_client import CameraError
        self.calls.append(("highlight", [r["message"] for r in rows]))
        self._maybe_fail("highlight")
        for r in rows:
            if r["pid"] != self.pid:
                raise CameraError(f"row from pid {r['pid']}, window shows {self.pid}")
            if self.search.lower() not in r["message"].lower():
                raise CameraError(f"row hidden by search {self.search!r}")
        return {"indices": list(range(len(rows)))}

    def capture(self, path):
        self.calls.append(("capture", pathlib.Path(path).name))
        self._maybe_fail("capture")
        pathlib.Path(path).write_bytes(self.png)
        return {"width": 1000, "height": 600, "scale": 1.25, "window": {"x": 0, "y": 0, "width": 800, "height": 480},
                "rows": [{"index": 0, "y": 40, "height": 16, "visible": True}], "indices": [0]}
