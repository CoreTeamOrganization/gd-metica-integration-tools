"""Per-game YAML config, merged over defaults.

    package: com.kkz.animal.skincare.games
    apk: builds/animal.apk
    test_user_ids: {trial: metica-force-test, holdout: metica-force-holdout}
    taps: {interstitial: [[540, 1650]], rewarded: [[540, 1820, 2.0]]}

Only `package` is required. See games/example.yaml for every key.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any, Optional

import yaml

# Canonical ad formats. The revenue log names them differently; see REVENUE_NAME.
FORMATS = ("banner", "interstitial", "rewarded", "mrec", "app_open")
FULLSCREEN = ("interstitial", "rewarded", "app_open")
DRIVERS = ("auto", "probe", "hook", "taps", "manual")

DEFAULTS: dict[str, Any] = {
    "package": None,
    "name": None,
    "apk": None,
    "drive": None,                  # Google Drive link to the APK (shared as "Anyone with the link")
    "adb": None,                    # path to adb; default: Unity's (from the Logcat Camera), PATH, $ANDROID_HOME
    # Checkouts of the other GD tools (default: next to this repo, see siblings.py)
    "validator_path": None,         # gd-ad-sdk-validator: devicelog.py
    "proxycatcher_path": None,      # proxycatcher: the blocking proxy
    "probe_path": None,             # gd-game-probe: Claude plays the game (act.js)
    "autopilot_path": None,         # gd-analytics-autopilot: test copy + traffic capture for Adjust
    # Who shows the ads. probe = Game Probe (Claude plays). auto = probe when its checkout and node are there,
    # else the GDSDK QA hook when the build answers, else taps from `taps`, else the tester by hand.
    "driver": "auto",
    "probe_model": "sonnet",
    "minutes": {"applovin": 10, "admob": 8, "metica": 10, "trial": 15, "holdout": 15, "adjust": 10},
    "counts": {"interstitial": 5, "rewarded": 5},   # per test ID
    "proxy_port": 9090,             # the blocking proxy (AppLovin ads, AdMob ads)
    "wire_port": 9092,              # gd-analytics-autopilot's traffic reader (Adjust)
    "remote_config_hosts": ["firebaseremoteconfig.googleapis.com"],
    "remote_block_seconds": 10,
    "applovin_hosts": ["applovin.com", "applvn.com"],   # gd-ad-sdk-validator hosts.py
    "switch_attempts": 3,           # launches before giving up on Metica being main
    "adjust_window": [-0.5, 3.0],   # s: an Adjust ad_revenue counts for a Metica line sent this long after it
    "dashboard": {"url": None, "state": "storage_state.json"},
    "qa_hook": {
        "enable_prop": "debug.gdsdk.qa",
        "action": "com.gamedistrict.gdsdk.QA_COMMAND",
        "ready_wait": 8,            # s to wait for "[QA] Hook ready" after the first launch
    },
    "test_user_prop": "debug.metica.test_user_id",
    "test_user_ids": {"trial": "metica-force-test", "holdout": "metica-force-holdout"},
    # FRAGILE: screen coordinates break when the game's UI or the device changes.
    # Each entry is a list of taps: [x, y] or [x, y, seconds_to_wait_after].
    # Keys: banner, interstitial, rewarded, mrec, app_open, close.
    "taps": {},
    # Formats this game has. The Metica step expects a revenue line for each (not app_open).
    "formats": ["banner", "interstitial", "rewarded", "mrec"],
    "admob": {"required": ["init", "banner_loaded", "appopen_showed"]},
    "applovin": {"required": ["banner_showing", "max_banner"], "optional": ["max_mrec"]},
    "retries": {"no_fill": 3},      # extra attempts when an ad does not show
    "timeouts": {                   # seconds
        "privacy": 180,             # first launch after pm clear: Game Probe accepts the privacy policy
        "no_privacy": 5,            # ...unless the main network line comes this soon (no privacy panel)
        "fresh": 90,                # first launch: session count + main network lines
        "remote": 120,              # "Remote Switch saved: Metica as pref"
        "relaunch": 60,             # a relaunch until "Using … as main AdNetwork"
        "admob": 60,                # each AdMob line
        "applovin": 60,             # each AppLovin line
        "ad": 45,                   # one ad, from the show request to its revenue line
        "ad_manual": 180,           # the same when the tester shows it by hand
        "ad_close": 60,             # a full-screen ad, from its revenue line to closed
        "impression": 15,           # LogImpressionEvent after an interstitial
    },
    # Seconds a full-screen ad is left on screen before the runner presses Back.
    "watch": {"interstitial": 6, "rewarded": 32, "app_open": 4},
    # Seconds between interstitials when the QA hook can't reset the cooldown.
    "interstitial_cooldown": 0,
    "app_open_background": 3,       # s in the background before coming back for an app open ad
    "pid_poll": 2.0,                # s between reads of the app's process ids
}

_PACKAGE = re.compile(r"^[A-Za-z][\w]*(\.[A-Za-z_][\w]*)+$")
_ADMOB_KEYS = ("init", "banner_loaded", "appopen_showed")
_APPLOVIN_KEYS = ("banner_showing", "max_banner", "max_mrec")


class ConfigError(ValueError):
    pass


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


class Config:
    def __init__(self, data: dict, path: Optional[Path] = None):
        self.data = data
        self.path = path
        self._validate()

    @classmethod
    def load(cls, path: Optional[Path] = None, overrides: Optional[dict] = None) -> "Config":
        data: dict = {}
        if path is not None:
            path = Path(path).expanduser()
            if not path.is_file():
                raise ConfigError(f"Config not found: {path}")
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError as e:
                raise ConfigError(f"{path}: not valid YAML: {e}") from e
            if not isinstance(data, dict):
                raise ConfigError(f"{path}: expected a mapping at the top level")
        merged = deep_merge(DEFAULTS, data)
        merged = deep_merge(merged, {k: v for k, v in (overrides or {}).items() if v is not None})
        cfg = cls(merged, path)
        # a relative apk path in the YAML is relative to the YAML file
        if cfg.data.get("apk") and path is not None and not (overrides or {}).get("apk"):
            apk = Path(cfg.data["apk"]).expanduser()
            if not apk.is_absolute():
                cfg.data["apk"] = str((path.parent / apk).resolve())
        return cfg

    def _validate(self) -> None:
        d = self.data
        pkg = d.get("package")
        if not pkg or not _PACKAGE.match(str(pkg)):
            raise ConfigError(f"package is missing or not a valid Android package name: {pkg!r}")
        if d["driver"] not in DRIVERS:
            raise ConfigError(f"driver must be one of {', '.join(DRIVERS)}, not {d['driver']!r}")
        bad = [f for f in d["formats"] if f not in FORMATS]
        if bad:
            raise ConfigError(f"formats: unknown {bad}; known: {', '.join(FORMATS)}")
        for group in ("trial", "holdout"):
            if not str(d["test_user_ids"].get(group) or "").strip():
                raise ConfigError(f"test_user_ids.{group} is empty")
        for k in d["admob"].get("required", []):
            if k not in _ADMOB_KEYS:
                raise ConfigError(f"admob.required: unknown {k!r}; known: {', '.join(_ADMOB_KEYS)}")
        for part in ("required", "optional"):
            for k in d["applovin"].get(part, []):
                if k not in _APPLOVIN_KEYS:
                    raise ConfigError(f"applovin.{part}: unknown {k!r}; known: {', '.join(_APPLOVIN_KEYS)}")
        for action, taps in (d.get("taps") or {}).items():
            if action not in FORMATS + ("close",):
                raise ConfigError(f"taps: unknown action {action!r}")
            for t in taps or []:
                if not (isinstance(t, (list, tuple)) and len(t) in (2, 3)
                        and all(isinstance(v, (int, float)) for v in t)):
                    raise ConfigError(f"taps.{action}: each tap is [x, y] or [x, y, wait], got {t!r}")

    # -- accessors --
    @property
    def package(self) -> str:
        return self.data["package"]

    @property
    def name(self) -> str:
        return self.data.get("name") or self.package

    @property
    def apk(self) -> Optional[str]:
        return self.data.get("apk")

    @property
    def driver(self) -> str:
        return self.data["driver"]

    @property
    def hook(self) -> dict:
        return self.data["qa_hook"]

    @property
    def test_user_prop(self) -> str:
        return self.data["test_user_prop"]

    @property
    def test_user_ids(self) -> dict:
        return self.data["test_user_ids"]

    def taps(self, action: str) -> list:
        return list((self.data.get("taps") or {}).get(action) or [])

    @property
    def formats(self) -> list[str]:
        return list(self.data["formats"])

    @property
    def admob_required(self) -> list[str]:
        return list(self.data["admob"].get("required", []))

    @property
    def applovin_required(self) -> list[str]:
        return list(self.data["applovin"].get("required", []))

    @property
    def applovin_optional(self) -> list[str]:
        return list(self.data["applovin"].get("optional", []))

    @property
    def no_fill_retries(self) -> int:
        return int(self.data["retries"].get("no_fill", 0))

    def timeout(self, key: str) -> float:
        return float(self.data["timeouts"][key])

    def watch(self, fmt: str) -> float:
        return float(self.data["watch"].get(fmt, 5))

    @property
    def interstitial_cooldown(self) -> float:
        return float(self.data.get("interstitial_cooldown") or 0)

    @property
    def app_open_background(self) -> float:
        return float(self.data.get("app_open_background") or 0)

    @property
    def pid_poll(self) -> float:
        return float(self.data["pid_poll"])

    def minutes(self, step: str) -> float:
        return float((self.data.get("minutes") or {}).get(step, 10))

    def count(self, fmt: str) -> int:
        return int((self.data.get("counts") or {}).get(fmt, 5))

    def opt(self, key: str) -> Optional[str]:
        return self.data.get(key)
