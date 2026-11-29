"""What every step shares: its result record, and the run context (device,
current log session, how ads are shown, waiting for log lines)."""

from __future__ import annotations

import time
from typing import Callable, Optional

from metica_qa import patterns as P
from metica_qa.camera_client import CameraError, row_of
from metica_qa.checks import ref
from metica_qa.config import FULLSCREEN, Config
from metica_qa.driver import LABEL, Driver
from metica_qa.logcat import Found, LogLine, LogSession, Where
from metica_qa.state import NO_CAMERA, RunState

FOLLOW_WAIT = 20.0   # s for a launched app's process to appear, so the Logcat window can select it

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

    def add(self, label: str, ok: bool, detail: str = "", refs: Optional[list] = None) -> bool:
        self.checks.append({"label": label, "ok": bool(ok), "detail": detail, "refs": list(refs or [])})
        return bool(ok)

    def note(self, text: str) -> None:
        self.notes.append(text)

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
                 camera=None):
        self.adb = adb
        self.cfg = cfg
        self.driver = driver
        self.state = state
        self.say = say
        self.camera = camera        # camera_client.Camera, or None for --no-camera
        self.session: Optional[LogSession] = None
        self.ad_problem = ""        # why the last show_ad() got nothing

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
        return s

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
        return m.group(1), m.group(2), ln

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
