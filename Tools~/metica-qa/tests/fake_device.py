"""A fake device for offline runs: answers the Adb calls the runner makes and
prints scripted logcat lines the way a GD SDK game would."""

from __future__ import annotations

import pathlib
import queue
import threading
from datetime import datetime

PKG = "com.kkz.animal.skincare.games"
GAME = f"{PKG}/com.unity3d.player.UnityPlayerActivity"
AD = f"{PKG}/com.applovin.adview.AppLovinFullscreenActivity"
OTHER_PID = 9999
REVENUE_NAME = {"banner": "Banner", "interstitial": "Interstitial", "rewarded": "Rewarded", "mrec": "MRec"}
TAPS = {(10, 10): "interstitial", (20, 20): "rewarded", (30, 30): "mrec", (40, 40): "banner"}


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
    def __init__(self, *, remote_config_metica=True, hook=False, no_fill=None, user_id_in_log=True):
        self.package = PKG
        self.serial = "FAKE01"
        self.path = "adb"
        self.dl = object()
        self.props: dict[str, str] = {}
        self.calls: list[tuple] = []
        self.streams: list[FakeStream] = []
        self.remote_config_metica = remote_config_metica
        self.hook = hook
        self.no_fill = dict(no_fill or {})
        self.user_id_in_log = user_id_in_log
        self.remote_saved = False
        self.sessions = 0
        self.pid = None
        self.next_pid = 1000
        self.metica_main = False
        self.ad_up = None
        self.backgrounded = False
        self.revenue_n = 0
        self.on_tap = None          # test hook: called before a tap is handled
        self._lock = threading.Lock()

    # -- log output --
    def line(self, tag, msg, level="I", pid=None):
        now = datetime.now()
        stamp = now.strftime("%m-%d %H:%M:%S.") + f"{now.microsecond // 1000:03d}"
        p = pid if pid is not None else self.pid
        raw = f"{stamp}  {p:>5}  {p:>5} {level} {tag:<8}: {msg}"
        for s in list(self.streams):
            if not s.done:
                s.q.put(raw)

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
        return {"serial": self.serial, "manufacturer": "Samsung", "model": "SM-A515F", "android": "13",
                "sdk": "33", "tz_offset": "+0500", "timezone": "Asia/Karachi"}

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

    def logcat_stream(self):
        s = FakeStream()
        self.streams.append(s)
        return s

    def launch(self):
        self.force_stop()
        self.calls.append(("launch",))
        self._boot()

    def launch_clean(self):
        self.force_stop()
        self.calls.append(("launch_clean",))
        self.remote_saved = False
        self.sessions = 0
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

    def logcat_buffer(self, size="16M"):
        self.calls.append(("logcat_buffer", size))
        return True

    def crashed(self):
        return False

    def resumed_activity(self):
        return AD if self.ad_up else GAME

    def launcher_activity(self):
        return GAME

    # -- the game --
    def _boot(self):
        self.pid = self.next_pid
        self.next_pid += 1
        self.sessions += 1
        self.metica_main = self.remote_saved
        # another app logs the opposite: catches checks that don't filter by process
        self.line("Monetization", "[SDK] Session Count : 1", "W", pid=OTHER_PID)
        self.line("Monetization", "[SDK] Using AppLovin as main AdNetwork (Unassigned)" if self.metica_main
                  else "[SDK] Using Metica as main AdNetwork (Metica)", "W", pid=OTHER_PID)
        self.line("Unity", "Initializing GDMonetization v6.2.1")
        self.line("Unity", "Initializing Metica SDK v2.45.6")
        if self.hook:
            self.line("Monetization", "[QA] Hook ready v1")
        self.line("Monetization", f"[SDK] Session Count : {self.sessions}", "W")
        if self.metica_main:
            self.line("Monetization", "[SDK] Using Metica as main AdNetwork (Metica)", "W")
            uid = self.props.get("debug.metica.test_user_id")
            if uid and self.user_id_in_log:
                self.line("MeticaSdk", f"MeticaInitConfig userId={uid}")
            self.show("banner")
        else:
            self.line("Monetization", "[SDK] Using AppLovin as main AdNetwork (Unassigned)", "W")
            self.line("Monetization", "[Admob] Successfully initialized")
            self.line("Monetization", "[Admob] Banner ad loaded")
            self.line("Monetization", "[Applovin] BANNER IS SHOWING")
            self.line("AppLovinSdk", '[MaxUnityAdManager] Showing BANNER with ad unit id "624e5a5af1b08836"')
            if self.remote_config_metica:
                self.line("Monetization", "[SDK] Remote Switch saved: Metica as pref")
                self.remote_saved = True
        self.line("YandexAds", "[Integration] MISSING ADAPTERS: mintegral", "E")

    def show(self, fmt):
        if self.no_fill.get(fmt, 0) > 0:
            self.no_fill[fmt] -= 1
            self.line("Monetization", f"[{fmt}] failed to load: No Fill", "W")
            return
        if not self.metica_main:
            if fmt == "mrec":
                self.line("AppLovinSdk", '[MaxUnityAdManager] Showing MREC with ad unit id "mrec01"')
            elif fmt == "app_open":
                self.line("Monetization", "[Admob] Appopen Showed")
                self.ad_up = "app_open"
            elif fmt in ("interstitial", "rewarded"):
                self.ad_up = fmt
            return
        if fmt not in REVENUE_NAME:
            return
        self.revenue_n += 1
        amount = f"0.00{self.revenue_n:02d}55222"
        self.line("Monetization", f"[Metica] {REVENUE_NAME[fmt]} revenue paid - AdUnit: unit_{fmt}, "
                                  f"Revenue: {amount}, Network: APPLOVIN_EXCHANGE")
        if fmt == "interstitial":
            self.line("Unity", f"[MeticaAnalytics] LogImpressionEvent: {amount}, Interstitial, unit_interstitial, "
                               "APPLOVIN_EXCHANGE")
        if fmt in ("interstitial", "rewarded"):
            self.ad_up = fmt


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
        return {"device": f"Samsung SM-A515F (id: {serial})", "changed": ["priority Info -> Verbose"]}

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
