"""What every step shares: its result record, and the run context (device,
current log session, how ads are shown, waiting for log lines)."""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from metica_qa import patterns as P
from metica_qa.camera_client import CameraError, row_of
from metica_qa.checks import ref
from metica_qa.config import FULLSCREEN, Config
from metica_qa.driver import LABEL, Driver
from metica_qa.logcat import Found, LogLine, LogSession, Where
from metica_qa.player import PRIVACY, Goal
from metica_qa.state import NO_CAMERA, RunState

FOLLOW_WAIT = 20.0   # s for a launched app's process to appear, so the Logcat window can select it
LATE_LINES = 5.0     # s to wait for log lines after Game Probe stops

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"


class StepError(RuntimeError):
    """The step cannot go on; its message is the reason shown in the summary."""


class Deadline:
    def __init__(self, seconds: float):
        self.end = time.monotonic() + seconds

    def left(self) -> float:
        return max(0.0, self.end - time.monotonic())


class StepRun:
    def __init__(self, key: str, title: str):
        self.key = key
        self.title = title
        self.checks: list[dict] = []
        self.notes: list[str] = []
        self.error = ""
        self.skipped = ""
        self.started = time.time()
        self.ended = 0.0

    on_change: Optional[Callable] = None   # the runner saves progress for the web UI

    def add(self, label: str, ok: bool, detail: str = "", refs: Optional[list] = None) -> bool:
        self.checks.append({"label": label, "ok": bool(ok), "detail": detail, "refs": list(refs or [])})
        self._changed()
        return bool(ok)

    def note(self, text: str) -> None:
        self.notes.append(text)
        self._changed()

    def _changed(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change(self)
            except Exception:  # noqa: BLE001 — progress for the UI must never stop a check
                pass

    def skip(self, why: str) -> None:
        self.skipped = why

    def fail(self, why: str) -> None:
        self.error = why

    @property
    def status(self) -> str:
        if self.skipped and not self.checks and not self.error:
            return SKIP
        if self.error or not self.checks or any(not c["ok"] for c in self.checks):
            return FAIL
        return PASS

    def to_json(self) -> dict:
        return {"key": self.key, "title": self.title, "status": self.status, "checks": self.checks,
                "notes": self.notes, "error": self.error, "skipped": self.skipped,
                "started": self.started, "ended": self.ended or time.time()}


class Context:
    def __init__(self, adb, cfg: Config, driver: Driver, state: RunState, say: Callable[[str], None] = print,
                 camera=None, player=None, proxy=None, traffic=None):
        self.adb = adb
        self.cfg = cfg
        self.driver = driver
        self.state = state
        self.say = say
        self.camera = camera        # camera_client.Camera, or None for --no-camera
        self.player = player        # player.ProbePlayer (Game Probe), or None: the driver shows each ad
        self.proxy = proxy          # proxy.Proxy, started on first use (AppLovin ads, AdMob ads)
        self.traffic = traffic      # traffic.Traffic (Adjust revenue callbacks)
        self.session: Optional[LogSession] = None
        self.ad_problem = ""        # why the last show_ad() got nothing
        self.tz = timezone.utc      # the phone's time zone: logcat times are phone-local
        self.clock_offset = 0.0     # computer clock minus phone clock, s
        self.notes: list[tuple[float, str]] = []   # Game Probe notes (epoch, text), for the ad map

    # -- what the build can print (from the APK scan; None = unknown, e.g. --no-install) --
    def build_logs(self, key: str) -> Optional[bool]:
        lits = ((self.state.data.get("meta") or {}).get("build") or {}).get("literals")
        return None if not lits else lits.get(key)

    # -- time --
    def set_clock(self, tz_offset: str, clock_offset: float) -> None:
        m = re.fullmatch(r"([+-])(\d\d)(\d\d)", (tz_offset or "").strip())
        if m:
            sign = 1 if m.group(1) == "+" else -1
            self.tz = timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3))))
        self.clock_offset = float(clock_offset or 0)

    def phone_epoch(self, ln: LogLine) -> Optional[float]:
        """The line's time on the phone clock, as epoch seconds (logcat threadtime has no year or zone)."""
        try:
            year = datetime.now(self.tz).year
            t = datetime.strptime(f"{year}-{ln.date} {ln.time}", "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=self.tz)
        except ValueError:
            return None
        if t.timestamp() - time.time() > 86400 * 30:   # a December line read in January
            t = t.replace(year=year - 1)
        return t.timestamp()

    def epoch(self, ln: LogLine) -> Optional[float]:
        """The line's time on this computer's clock."""
        e = self.phone_epoch(ln)
        return None if e is None else e + self.clock_offset

    # -- sessions --
    def new_session(self, label: str, clear: bool = False) -> LogSession:
        """Stop the app, start a fresh raw log file, then launch (after `pm clear` if asked)."""
        self.end_session()
        self.adb.force_stop()
        self.adb.logcat_clear()
        path = self.state.session_path(label)
        s = LogSession(self.adb, label, path, poll=self.cfg.pid_poll).start()
        self.session = s
        self.state.add_session(s)
        self.driver.bind(s)
        self.say(f"  {path.name}: {'pm clear, ' if clear else ''}launch")
        if clear:
            self.adb.launch_clean()
        else:
            self.adb.launch()
        self.follow(s)
        if clear:
            # a first launch can hang before its privacy panel answers (seen on com.ig.gun.flip.battle: Unity's main
            # thread stopped at "Firebase dependencies still not available", Accept did nothing): clear and relaunch
            tries = 1 + int(self.cfg.data.get("privacy_relaunches", 1))
            for i in range(1, tries + 1):
                if self.pass_privacy(s):
                    break
                if i == tries:
                    # nothing in this check can happen past a hung privacy panel: say so, do not play on
                    raise StepError(f"The game never got past its privacy panel in {tries} cleared launch(es) "
                                    f"({s.path.name}). The last log lines show where it stopped.")
                self.say(f"  the game did not get past its privacy panel: pm clear and launch again ({i + 1} of {tries})")
                self.adb.force_stop()
                self.adb.launch_clean()
                self.follow(s)
        return s

    def pass_privacy(self, s: LogSession) -> bool:
        """Data cleared: the game shows its privacy policy first, and the GD SDK (ads, Remote Config, the main
        network) starts only once it is accepted. Game Probe taps Accept; without it, the tester does.
        Done (True) when the acceptance (or the main network, for a game without the panel) is in the log."""
        done = lambda: bool(s.find(P.PRIVACY_ACCEPTED) or s.find(P.MAIN_ANY))  # noqa: E731
        timeout = self.cfg.timeout("privacy")
        if s.wait_for(P.MAIN_ANY, self.cfg.timeout("no_privacy")):   # no privacy panel in this game
            return True
        if self.player is None:
            self.say("  Accept the privacy policy on the phone, if it asks.")
            deadline = Deadline(timeout)
            while not done() and deadline.left() > 0:
                time.sleep(0.5)
            return done()
        self.player.start(f"privacy_{s.label}", [], "", max(1.0, timeout / 60), template=PRIVACY)
        deadline = Deadline(timeout)
        try:
            while not done() and deadline.left() > 0 and self.player.running():
                time.sleep(0.5)
        finally:
            self.player.stop(grace=20)
        if not done():      # the acceptance can reach the log just after Game Probe ended
            s.wait_for(P.PRIVACY_ACCEPTED, LATE_LINES)
        if s.find(P.PRIVACY_ACCEPTED):
            self.say("  privacy policy accepted (Game Probe)")
        elif not done():
            err = self.player.error()
            self.say(f"  the privacy policy was not accepted: {err}" if err else
                     f"  the privacy policy was not accepted within {timeout:.0f} s")
        return done()

    def follow(self, s: LogSession) -> None:
        """Point the Logcat window at the new process, so it reads this session from its first line.

        A failure here is kept on the session: each screenshot of it then fails with the reason.
        """
        s.camera_pid = ""
        s.camera_error = ""
        if self.camera is None:
            return
        deadline = Deadline(FOLLOW_WAIT)
        pid = ""
        while not pid and deadline.left() > 0:
            pid = self.adb.main_pid()
            if not pid:
                time.sleep(0.3)
        if not pid:
            s.camera_error = f"the app's process did not appear within {FOLLOW_WAIT:.0f} s of the launch"
            return
        try:
            self.camera.select_process(self.cfg.package, int(pid))
            s.camera_pid = pid
        except CameraError as e:
            s.camera_error = str(e)
            self.say(f"  Logcat Camera: {e}")

    def end_session(self) -> None:
        if self.session is not None:
            self.session.stop()
            self.state.save()
            self.session = None

    def wait_main(self, s: LogSession, timeout: float) -> Optional[tuple[str, str, object]]:
        """(network, pref, line) from '[SDK] Using X as main AdNetwork (Y)'; sets s.main."""
        found = s.wait_for(P.MAIN_ANY, timeout)
        if not found:
            return None
        ln, m = found[0]
        s.main = m.group(1)
        return m.group(1), m.group(2) or "no pref in the line", ln

    def ensure_main(self, r: StepRun, network: str) -> LogSession:
        """A session whose app runs `network` as main: the current one, or a new launch."""
        s = self.session
        if s is not None and s.main == network and not s.died():
            return s
        if network == "AppLovin":
            s = self.new_session(f"{r.key}_fresh", clear=True)
            got = self.wait_main(s, self.cfg.timeout("fresh"))
        else:
            s = self.new_session(r.key)
            got = self.wait_main(s, self.cfg.timeout("relaunch"))
        if got is None:
            raise StepError(f"The app never logged '{P.MAIN_ANY.text}' ({self.why_missing(s, P.MAIN_ANY, 0)}).")
        net, pref, ln = got
        if net != network:
            hint = ("the Metica remote switch is not saved on this device: run the remote step first"
                    if network == "Metica" else "even after pm clear")
            raise StepError(f"The app uses {net} as main AdNetwork ({pref}), not {network}: {hint}. "
                            f"({s.path.name}:{ln.lineno})")
        r.note(f"Ran in {s.path.name} ({net} is main).")
        return s

    # -- screenshots --
    def shoot(self, r: StepRun, name: str, search: str, proof: list[LogLine]) -> dict:
        """One Logcat window screenshot of the current session: `search` typed in, `proof` rows selected.

        Taken now, while the session is the one in the window: the next session clears the device log.
        The screenshot is evidence, so a failed one fails the step.
        """
        s = self.session
        entry = self.state.shot(r.key, name, session_file=s.path.name, filter=search,
                                proof=[ref(s.path.name, ln) for ln in proof])
        if self.camera is None:
            entry["status"] = NO_CAMERA
            return entry
        label = f"Screenshot {entry['file']} (search '{search}')"
        hidden = [ln for ln in proof if search.lower() not in ln.msg.lower()]
        try:
            if hidden:
                raise CameraError(f"proof line {s.path.name}:{hidden[0].lineno} does not contain '{search}', so the "
                                  "window would not show it")
            if not s.camera_pid:
                raise CameraError(s.camera_error or "the Logcat window is not following this session's process")
            self.camera.set_filter(search)
            if proof:
                self.camera.highlight([row_of(ln) for ln in proof])
            res = self.camera.capture(self.state.folder / entry["file"])
        except CameraError as e:
            entry["status"] = f"failed: {e}"
            r.add(label, False, str(e))
            return entry
        entry["status"] = "ok" if proof else "ok (no proof line to select)"
        entry["capture"] = {k: res.get(k) for k in ("width", "height", "scale", "window", "rows", "indices")}
        r.add(label, True, "" if proof else "nothing to select: the check above failed")
        self.state.save()
        return entry

    # -- checks --
    def refs(self, s: LogSession, found: list[Found]) -> list[dict]:
        return [ref(s.path.name, ln) for ln, _ in found]

    @staticmethod
    def lines(found: list[Found]) -> list[LogLine]:
        return [ln for ln, _ in found]

    def why_missing(self, s: LogSession, pattern: P.Pattern, timeout: float, count: int = 1, got: int = 0,
                    since: int = 0) -> str:
        parts = []
        if count > 1:
            parts.append(f"{got} of {count} found")
        if not s.ever_alive:
            parts.append("the app process was never seen running")
        elif s.died():
            # an unplugged device looks the same as a dead app; this raises AdbError and ends the run
            self.adb.ensure_connected()
            crashed = False
            try:
                crashed = self.adb.crashed()
            except Exception:  # noqa: BLE001
                pass
            parts.append("the app stopped running" + (" (am_crash in the events log)" if crashed else ""))
        elif timeout:
            parts.append(f"not seen within {timeout:.0f} s")
        else:
            parts.append("not seen")
        other = s.find_other_tag(pattern, since)
        if other:
            parts.append(f"the text is there under tag '{other[0].tag}', not '{pattern.tag}' "
                         f"({s.path.name}:{other[0].lineno})")
        return "; ".join(parts)

    def record(self, r: StepRun, pattern: P.Pattern, found: list[Found], s: LogSession, timeout: float, *,
               label: Optional[str] = None, count: int = 1, since: int = 0, missing: str = "") -> bool:
        """Add a check for `found`. `missing` replaces the generic reason when it fails."""
        ok = len(found) >= count
        why = ""
        if not ok:
            why = self.why_missing(s, pattern, timeout, count, len(found), since)
            if missing:
                head = f"{len(found)} of {count} found; " if count > 1 else ""
                tag_hint = [p for p in why.split("; ") if p.startswith("the text is there")]
                why = "; ".join([head + missing] + tag_hint)
        return r.add(label or pattern.text, ok, why, self.refs(s, found))

    def expect(self, r: StepRun, pattern: P.Pattern, timeout: float, *, label: Optional[str] = None,
               where: Where = None, count: int = 1, since: int = 0) -> list[Found]:
        s = self.session
        found = s.wait_for(pattern, timeout, count=count, since=since, where=where)
        ok = self.record(r, pattern, found, s, timeout, label=label, count=count, since=since)
        return found if ok else []

    # -- ads --
    def show_ad(self, r: StepRun, fmt: str, pattern: P.Pattern, where: Where = None) -> list[Found]:
        """Show one ad of `fmt` until `pattern` is logged, retrying no-fill; closes full-screen ads."""
        s = self.session
        attempts = 1 + self.cfg.no_fill_retries
        self.ad_problem = ""
        t = 0.0
        for i in range(1, attempts + 1):
            mark = s.mark()
            if fmt == "interstitial":
                self.driver.ready_for_next_interstitial()
            how = self.driver.show(fmt)
            t = self.cfg.timeout("ad_manual" if how == "manual" else "ad")
            found = s.wait_for(pattern, t, since=mark, where=where)
            if fmt in FULLSCREEN and (found or self.driver.ad_on_screen()):
                closed, detail = self.driver.close_fullscreen(fmt, how)
                if not closed:
                    raise StepError(f"The {LABEL[fmt]} ad did not close: {detail}")
                if detail:
                    r.note(detail)
                if not found:
                    r.note(f"A {LABEL[fmt]} ad showed but '{pattern.text}' was not logged (attempt {i}).")
            if found:
                return found
            if s.died():
                self.ad_problem = f"the app stopped running while waiting for a {LABEL[fmt]} ad"
                return []
            if i < attempts:
                self.say(f"  no {LABEL[fmt]} ad (attempt {i}/{attempts}, no fill?): trying again")
        self.ad_problem = f"no {LABEL[fmt]} ad after {attempts} attempt(s) of {t:.0f} s each"
        return []

    # -- Metica as main, with the retry rule --
    def launch_metica(self, r: StepRun, label: str, clear: bool = False) -> LogSession:
        """Launch until the game says Metica is main, up to `switch_attempts` launches.

        The retry rule: if a launch starts on AppLovin (ads started before the Metica remote value arrived), kill
        the game and launch again. Each attempt is its own raw log file and a note on the step.
        """
        attempts = int(self.cfg.data.get("switch_attempts") or 3)
        s = None
        for i in range(1, attempts + 1):
            s = self.new_session(label if i == 1 else f"{label}_attempt{i}", clear=clear and i == 1)
            got = self.wait_main(s, self.cfg.timeout("fresh" if clear and i == 1 else "relaunch"))
            if got and got[0] == "Metica":
                if i > 1:
                    r.note(f"Metica was main on attempt {i} ({s.path.name}:{got[2].lineno}).")
                return s
            said = f"{got[0]} is main ({s.path.name}:{got[2].lineno})" if got else \
                self.why_missing(s, P.MAIN_ANY, self.cfg.timeout("relaunch"))
            r.note(f"Attempt {i}: {said}. Game killed and launched again.")
        raise StepError(f"Metica never became main in {attempts} launches. Is Metica on in Firebase Remote Config, "
                        "and did the game fetch it?")

    # -- playing until the log has what the check needs --
    def missing(self, goals: list[Goal]) -> list[Goal]:
        s = self.session
        out = []
        for g in goals:
            g.found = s.find(g.pattern, where=g.where)
            if len(g.found) < g.count:
                out.append(g)
        return out

    def play_until(self, r: StepRun, key: str, goals: list[Goal]) -> None:
        """Play until every goal has its count of log lines, or the step's minutes are up.

        Game Probe plays when it is the player (it is told the ads to show and the ad map); otherwise the driver
        asks for each missing ad in turn (QA hook, taps or the tester), with no-fill retries.
        """
        if not self.missing(goals):
            return
        minutes = self.cfg.minutes(key)
        if self.player is not None:
            from metica_qa import admap
            todo = self.missing(goals)
            extra = admap.prompt_block(admap.recall(self.cfg.package)) + self.play_hints()
            self.player.start(key, todo, extra, minutes)
            deadline = Deadline(minutes * 60)
            restarted = False
            try:
                while self.missing(goals) and deadline.left() > 0:
                    if not self.player.running():
                        err = self.player.error()
                        if err:
                            raise StepError(f"Game Probe stopped: {err}")
                        if restarted or deadline.left() < 60:
                            break
                        # Claude ended its run with time left: carry on once, like Game Probe does
                        restarted = True
                        r.note("Game Probe ended early; it carried on once.")
                        self.player.start(key, self.missing(goals), self.play_hints(), deadline.left() / 60)
                    time.sleep(1.0)
            finally:
                self.player.stop()
                self.collect_notes()
            # an ad's revenue line can land just after the play ended
            grace = Deadline(LATE_LINES)
            while self.missing(goals) and grace.left() > 0:
                time.sleep(0.2)
            for g in self.missing(goals):
                g.problem = f"not shown within {minutes:g} min of Game Probe play ({len(g.found)} of {g.count})"
            return
        for g in self.missing(goals):
            while len(g.found) < g.count:
                if not self.show_ad(r, g.fmt, g.pattern, g.where):
                    g.problem = self.ad_problem
                    break
                g.found = self.session.find(g.pattern, where=g.where)

    def play_hints(self) -> str:
        """The game's own play hints from its YAML (play_hints: [...]), for Game Probe's goal."""
        hints = [str(h).strip() for h in (self.cfg.data.get("play_hints") or []) if str(h).strip()]
        return ("What is known about this game's ads:\n" + "\n".join(f"- {h}" for h in hints) + "\n") if hints else ""

    def collect_notes(self) -> None:
        if self.player is None:
            return
        start = self.player.started_at()
        for a in self.player.actions():
            if a.get("cmd") == "note" and a.get("text"):
                self.notes.append((start + float(a.get("t") or 0), str(a["text"])[:200]))

    # -- the blocking proxy (AppLovin ads, AdMob ads) --
    def route_proxy(self):
        if self.proxy is None:
            from metica_qa.proxy import Proxy
            self.proxy = Proxy(int(self.cfg.data.get("proxy_port") or 9090), self.say, self.cfg.opt("proxycatcher_path"))
        self.proxy.start()
        self.proxy.route(self.adb)
        return self.proxy

    def unroute_proxy(self) -> None:
        if self.proxy is not None:
            try:
                self.proxy.block([])
            finally:
                self.proxy.unroute()

    # -- the traffic capture (Adjust revenue callbacks) --
    def traffic_for(self):
        if self.traffic is None:
            from metica_qa.traffic import Traffic
            self.traffic = Traffic(self.cfg, self.adb, self.state.folder, self.say)
        return self.traffic

    # -- the Metica dashboard card (test IDs) --
    dash = None
    dash_reason = "dashboard not set up"

    def dashboard(self, r: StepRun, group: str) -> None:
        from metica_qa.dashboard import TITLE, DashboardError
        name = f"{group}_dashboard"
        if self.dash is None:
            self.state.shot(r.key, name, session_file=None, filter=None, proof=[], kind="dashboard",
                            status=f"skipped: {self.dash_reason}")
            return
        entry = self.state.shot(r.key, name, session_file=None, filter=None, proof=[], kind="dashboard")
        try:
            res = self.dash.capture(group, self.state.folder / entry["file"])
        except DashboardError as e:
            entry["status"] = f"failed: {e}"
            r.add(f"Screenshot {entry['file']} (Metica dashboard)", False, str(e))
            return
        entry["status"] = "ok"
        entry["capture"] = res
        r.add(f'Dashboard: "{TITLE[group]} passed"', res["passed"], res["text"][:120])
        r.add('Dashboard: "5 / 5 impressions"', res["impressions_ok"], res.get("impressions") or "not on the card")
