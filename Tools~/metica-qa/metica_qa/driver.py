"""How the runner gets the game to show ads.

1. GDSDK QA hook (docs/gdsdk-qa-hook.md): an adb broadcast per command. Used
   when the build logs "[QA] Hook ready" after `setprop debug.gdsdk.qa 1`.
2. Screen taps from the game config (`taps:`). FRAGILE: coordinates break when
   the game's UI, the device or its resolution changes.
3. Manual: the runner asks the tester and waits for the log line.

Whichever is used, pass/fail only ever comes from the log.
"""

from __future__ import annotations

import time
from typing import Callable, Optional

from metica_qa import patterns as P
from metica_qa.config import FULLSCREEN, Config

HOOK_CMD = {"banner": "show_banner", "interstitial": "show_interstitial", "rewarded": "show_rewarded",
            "mrec": "show_mrec", "app_open": "show_app_open"}
LABEL = {"banner": "banner", "interstitial": "interstitial", "rewarded": "rewarded", "mrec": "MREC",
         "app_open": "app open"}

BACK_EVERY = 4.0       # s between Back presses while a full-screen ad stays up
BACKS_BEFORE_TAP = 3   # Back presses before the configured close tap is tried


class DriverError(RuntimeError):
    pass


class Driver:
    def __init__(self, adb, cfg: Config, say: Callable[[str], None] = print,
                 sleep: Optional[Callable[[float], None]] = None):
        self.adb = adb
        self.cfg = cfg
        self.say = say
        self.sleep = sleep or (lambda s: time.sleep(s))
        self.session = None
        self.used: set[str] = set()        # for the summary: hook / taps / manual / home + back
        self._hook: Optional[bool] = None  # answered once per run: it is a property of the build
        self._game_activity = ""
        self._last_interstitial = 0.0

    def bind(self, session) -> None:
        self.session = session

    # -- which way --
    def hook_available(self) -> bool:
        if self.cfg.driver in ("taps", "manual"):
            return False
        if self._hook is not None:
            return self._hook
        if self.session is None:
            return False
        found = self.session.wait_for(P.QA_HOOK_READY, float(self.cfg.hook.get("ready_wait", 8)))
        self._hook = bool(found)
        if not self._hook:
            if self.cfg.driver == "hook":
                raise DriverError(
                    "driver is 'hook', but the build never logged '[QA] Hook ready'. It needs the GDSDK QA hook "
                    f"(docs/gdsdk-qa-hook.md) and a launch after `setprop {self.cfg.hook['enable_prop']} 1`.")
            self.say("  QA hook not in this build: using taps from the config where set, otherwise asking you.")
        return self._hook

    def how(self, action: str) -> str:
        if self.hook_available():
            return "hook"
        if self.cfg.taps(action):
            return "taps"
        if self.cfg.driver == "taps":
            raise DriverError(f"driver is 'taps', but taps.{action} is not set in the game config")
        return "manual"

    # -- actions --
    def _broadcast(self, cmd: str, arg: Optional[str] = None) -> None:
        extras = {"cmd": cmd}
        if arg is not None:
            extras["arg"] = arg
        self.adb.broadcast(self.cfg.hook["action"], extras)

    def _taps(self, action: str) -> None:
        for t in self.cfg.taps(action):
            self.adb.tap(t[0], t[1])
            self.sleep(float(t[2]) if len(t) > 2 else 1.0)

    def show(self, fmt: str) -> str:
        """Ask for one ad of `fmt`. Returns how: hook, taps, manual or background."""
        if fmt in FULLSCREEN:
            self._game_activity = self.adb.resumed_activity()
        if fmt == "interstitial":
            self._last_interstitial = time.monotonic()
        if fmt == "app_open" and not self.hook_available() and not self.cfg.taps("app_open"):
            # no hook, no taps: send the game to the background and back, which is
            # what triggers an app open ad
            self.used.add("home + back")
            self.adb.home()
            self.sleep(self.cfg.app_open_background)
            self.adb.bring_to_front()
            return "background"
        how = self.how(fmt)
        self.used.add(how)
        if how == "hook":
            self._broadcast(HOOK_CMD[fmt])
        elif how == "taps":
            self._taps(fmt)
        else:
            self.say(f"  >> Please show one {LABEL[fmt]} ad in the game now.")
        return how

    def ready_for_next_interstitial(self) -> None:
        """Skip the game's interstitial cooldown (hook), or wait it out."""
        if self.hook_available():
            self._broadcast("ready_for_next_interstitial")
            return
        cooldown = self.cfg.interstitial_cooldown
        if cooldown and self._last_interstitial:
            left = cooldown - (time.monotonic() - self._last_interstitial)
            if left > 0:
                self.say(f"  waiting {left:.0f} s for the interstitial cooldown")
                self.sleep(left)

    def force_main_network(self, network: str) -> None:
        if not self.hook_available():
            raise DriverError("forcing the main network needs the GDSDK QA hook")
        self._broadcast("force_main_network", network)

    # -- full-screen ads --
    def _in_game(self, activity: str) -> bool:
        game = self._game_activity or self.adb.launcher_activity()
        return bool(activity) and activity == game

    def ad_on_screen(self) -> bool:
        act = self.adb.resumed_activity()
        return bool(act) and not self._in_game(act)

    def close_fullscreen(self, fmt: str, how: str) -> tuple[bool, str]:
        """Wait for a full-screen ad to close, pressing Back once it has had its watch time.

        Closed means the activity in front is the game's again (the one in front
        before the ad). Returns (closed, note).
        """
        timeout = self.cfg.timeout("ad_close")
        watch = self.cfg.watch(fmt)
        start = time.monotonic()
        saw_ad = told = tapped = False
        backs = 0
        last_back = 0.0
        while time.monotonic() - start < timeout:
            act = self.adb.resumed_activity()
            elapsed = time.monotonic() - start
            if act and not self._in_game(act):
                saw_ad = True
            elif act and self._in_game(act):
                if saw_ad:
                    return True, ""
                if elapsed > 5:
                    return True, f"{LABEL[fmt]} ad was not seen in front (closed already, or not its own screen)"
            if not act and elapsed > watch + 5 and not saw_ad:
                return True, "could not read the activity in front; assumed closed"
            if how == "manual":
                if not told:
                    self.say(f"  >> Close the {LABEL[fmt]} ad when it lets you.")
                    told = True
            elif saw_ad and elapsed >= watch and time.monotonic() - last_back >= BACK_EVERY:
                if backs >= BACKS_BEFORE_TAP and not tapped and self.cfg.taps("close"):
                    self._taps("close")
                    tapped = True
                else:
                    self.adb.back()
                    backs += 1
                last_back = time.monotonic()
            self.sleep(1.0)
        return False, f"{LABEL[fmt]} ad still on screen after {timeout:.0f} s"
