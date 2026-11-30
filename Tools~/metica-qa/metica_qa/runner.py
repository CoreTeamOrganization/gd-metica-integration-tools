"""One run: get the build (Drive or a file), install it, ask the dev to turn Metica on, run each check in order,
write summary.md, and put the phone back however the run ends."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable, Optional

from metica_qa import apkinfo, checks, drive
from metica_qa.adb import Adb, AdbError, find_adb, list_devices
from metica_qa.camera_client import CameraError
from metica_qa.cleanup import Cleanup
from metica_qa.config import Config
from metica_qa.dashboard import Dashboard, DashboardError
from metica_qa.driver import Driver, DriverError
from metica_qa.logcat import read_file
from metica_qa.player import PlayerError, ProbePlayer
from metica_qa.proxy import ProxyError
from metica_qa.siblings import Missing
from metica_qa.state import RunState
from metica_qa.steps import STEPS, resolve
from metica_qa.steps.base import PASS, Context, StepError, StepRun
from metica_qa.summary import overall, render
from metica_qa.traffic import TrafficError
from metica_qa.validator_lib import ValidatorMissing

STEP_ERRORS = (StepError, DriverError, PlayerError, ProxyError, TrafficError, DashboardError, Missing)


class RunError(RuntimeError):
    pass


def pick_serial(adb_path: str, serial: Optional[str]) -> str:
    if serial:
        return serial
    ready = [s for s, state in list_devices(adb_path) if state == "device"]
    if not ready:
        raise RunError("No Android device attached (adb devices lists none ready).")
    if len(ready) > 1:
        raise RunError(f"Several devices attached ({', '.join(ready)}); pick one with --device.")
    return ready[0]


def adb_path(cfg: Config, unity_adb: str = "", say: Callable[[str], None] = print) -> str:
    """The adb to use. With the Logcat Camera, Unity's own adb: two different adb versions on one
    machine keep killing each other's server, and the Logcat window loses the device each time."""
    if cfg.data.get("adb"):
        path = find_adb(cfg.data["adb"])
        if unity_adb and Path(unity_adb).resolve() != Path(path).resolve():
            say(f"  warning: config adb {path} is not Unity's ({unity_adb}); if their versions differ, the "
                "Logcat window will keep disconnecting.")
        return path
    if unity_adb and Path(unity_adb).is_file():
        say(f"Using Unity's adb (the Logcat window's): {unity_adb}")
        return unity_adb
    return find_adb(None)


def make_adb(cfg: Config, serial: Optional[str], unity_adb: str = "", say: Callable[[str], None] = print) -> Adb:
    path = adb_path(cfg, unity_adb, say)
    return Adb(path, pick_serial(path, serial), cfg.package, cfg.data.get("validator_path"))


def keep_computer_awake(on: bool) -> bool:
    """Windows: keep the display on (so the idle lock does not come) while the run lasts. True when set.

    SetThreadExecutionState holds for the calling thread, the runner's, until it is reset or the thread ends."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x00000001, 0x00000002
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED if on else 0)
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))  # type: ignore[attr-defined]
    except (OSError, AttributeError):
        return False


def start_camera(camera, adb: Adb, say: Callable[[str], None]) -> dict:
    """Logcat window open, on this device, every line shown. Returns what goes in run.json."""
    camera.show()
    dev = camera.set_device(adb.serial)
    for change in dev.get("changed") or []:
        say(f"  Logcat window: {change}")
    adb.logcat_buffer("16M")
    info = camera.info
    return {"url": camera.url, "logcat_package": info.get("packageVersion"), "unity": info.get("unityVersion"),
            "platform": info.get("platform"), "pixels_per_point": info.get("pixelsPerPoint"),
            "device": dev.get("device"), "adb": adb.path}


def _logging(say: Callable[[str], None], path: Path) -> Callable[[str], None]:
    """say() that also appends to progress.log (what the web UI shows as "what is happening")."""
    def both(msg: str) -> None:
        say(msg)
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
        except OSError:
            pass
    return both


def make_player(cfg: Config, adb: Adb, folder: Path, say: Callable[[str], None]):
    """Game Probe when the config allows it and it is set up; None means the driver shows each ad."""
    if cfg.driver == "probe" or (cfg.driver == "auto" and ProbePlayer.available(cfg)):
        try:
            return ProbePlayer(cfg, adb, folder, say)
        except (PlayerError, Missing) as e:
            raise RunError(f"Game Probe cannot play: {e}") from e
    if cfg.driver == "auto":
        say("  Game Probe is not set up (gd-game-probe checkout, node, npm install): "
            "the QA hook, taps or you show the ads.")
    return None


def make_dashboard(cfg: Config, keys: list[str], say: Callable[[str], None]):
    if not {"trial", "holdout"} & set(keys):
        return None, "no test ID check in this run"
    try:
        return Dashboard(cfg, say), ""
    except DashboardError as e:
        say(f"  Metica dashboard: {e}")
        return None, str(e)


_last_progress = [0.0]


def progress(state: RunState, r: StepRun, force: bool = False) -> None:
    """The check being run, saved in run.json at most once a second (read by the web UI)."""
    if not force and time.time() - _last_progress[0] < 1.0:
        state.data["current"] = r.to_json()
        return
    _last_progress[0] = time.time()
    state.data["current"] = r.to_json()
    state.save()


def finish(state: RunState) -> None:
    """Flags and versions from every session's raw file, then summary.md."""
    groups, versions = [], {}
    for sess in state.sessions():
        path = state.folder / sess["file"]
        if not path.is_file():
            continue
        pids = set(sess.get("pids", []))
        lines = [ln for ln in read_file(path) if ln.pid in pids]
        groups.append(checks.scan_flags(lines, sess["file"]))
        for k, v in checks.read_versions(lines).items():
            versions.setdefault(k, v)
    state.data["flags"] = checks.merge_flags(groups)
    state.data["versions"] = versions
    state.data["finished"] = time.time()
    state.save()
    (state.folder / "summary.md").write_text(render(dict(state.data, sessions=state.sessions())),
                                             encoding="utf-8")


def run(cfg: Config, *, serial: Optional[str] = None, steps: Optional[list[str]] = None,
        resume: Optional[str | bool] = None, out: Path = Path("qa-runs"), install: bool = True,
        adb: Optional[Adb] = None, camera=None, player="auto", proxy=None, traffic=None, dashboard="auto",
        confirm: Optional[Callable[[str], None]] = None,
        say: Callable[[str], None] = print) -> tuple[int, Optional[RunState]]:
    """Returns (exit code, state). 0 = every check that ran passed.

    `camera`: a camera_client.Camera for Logcat window screenshots, or None (--no-camera).
    `player`: "auto" (Game Probe when set up), a player object, or None (the driver shows each ad).
    `confirm(text)`: asks the dev to turn Metica on in Remote Config and waits; None skips the question."""
    keys = resolve(steps)
    apk = cfg.apk
    if cfg.data.get("drive") and install and not resume:
        say("Getting the build from Google Drive")
        try:
            apk = str(drive.fetch(cfg.data["drive"], Path(out) / "downloads", say))
        except drive.DriveError as e:
            raise RunError(str(e)) from e
    build = None
    if apk and install and not resume:
        try:
            build = apkinfo.scan(Path(apk))
        except (apkinfo.ApkError, OSError) as e:
            raise RunError(str(e)) from e
        errors, warnings = apkinfo.problems(build)
        if errors:
            raise RunError(" ".join(errors))
        for w in warnings:
            say(f"  warning: {w}")
        if build["package"] != cfg.package:
            raise RunError(f"The APK is {build['package']}, the config is for {cfg.package}.")
    try:
        unity_adb = camera.probe().get("adbPath", "") if camera is not None else ""
        adb = adb or make_adb(cfg, serial, unity_adb, say)
        adb.dl          # fail now, not mid-run, if the validator checkout is missing
        adb.ensure_connected()
        camera_meta = start_camera(camera, adb, say) if camera is not None else None
    except (AdbError, ValidatorMissing, CameraError) as e:
        raise RunError(str(e)) from e

    if resume:
        folder = Path(resume) if isinstance(resume, (str, Path)) else RunState.latest(out, cfg.package)
        if folder is None:
            raise RunError(f"Nothing to resume under {out}/{cfg.package}.")
        state = RunState.load(folder)
        name, _ = adb.app_version()
        if name != state.data["meta"].get("app_version"):
            raise RunError(f"Device has {cfg.package} {name or '(not installed)'}, the run in {folder} was "
                           f"{state.data['meta'].get('app_version')}. Start a new run instead.")
        state.data.pop("interrupted", None)
        state.data.pop("aborted", None)
        say(f"Resuming {folder}")
        say = _logging(say, state.folder / "progress.log")
    else:
        if install and apk:
            say(f"Installing {apk}")
            try:
                adb.install(apk)
            except AdbError as e:
                raise RunError(str(e)) from e
        elif not adb.is_installed():
            raise RunError(f"{cfg.package} is not installed on the device; pass --apk or --drive.")
        name, code = adb.app_version()
        meta = {"package": cfg.package, "name": cfg.name, "app_version": name, "version_code": code,
                "apk": apk, "drive": cfg.data.get("drive"), "build": build,
                "config": str(cfg.path) if cfg.path else None,
                "driver": cfg.driver,
                "device": adb.device_info(), "started": time.time(), "steps": keys}
        state = RunState.create(out, cfg.package, name, meta)
        say(f"Run folder: {state.folder}")
        say = _logging(say, state.folder / "progress.log")
        if confirm is not None:
            try:
                confirm(f"Turn Metica on in Firebase Remote Config for {cfg.package}, then press Enter to start.")
            except (KeyboardInterrupt, EOFError):
                say("\nStopped before any check ran. Nothing on the phone was changed. "
                    "When Metica is on, run again with --metica-on.")
                return 130, state
            state.data["meta"]["metica_on_confirmed"] = time.time()

    state.data["meta"]["camera"] = camera_meta
    if player == "auto":
        player = make_player(cfg, adb, state.folder, say)
    state.data["meta"]["player"] = "Game Probe (Claude)" if player is not None else cfg.driver
    if dashboard == "auto":
        dash, dash_reason = make_dashboard(cfg, keys, say)
    else:
        dash, dash_reason = dashboard, "" if dashboard is not None else "dashboard not set up"
    driver = Driver(adb, cfg, say)
    ctx = Context(adb, cfg, driver, state, say, camera, player=player, proxy=proxy, traffic=traffic)
    ctx.dash, ctx.dash_reason = dash, dash_reason
    try:
        ctx.set_clock(state.data["meta"]["device"].get("tz_offset", ""), adb.clock_offset())
    except Exception as e:  # noqa: BLE001 — matching then uses the phone's time zone only
        say(f"  could not compare the phone's clock with this computer's: {e}")
    todo = [(k, t, fn) for k, t, fn in STEPS if k in keys]
    cleanup = Cleanup(say)
    try:
        with cleanup:
            cleanup.add("stop log capture", ctx.end_session)
            cleanup.add(f"reset {cfg.test_user_prop}", lambda: adb.setprop(cfg.test_user_prop, ""))
            stay = adb.stay_on()
            cleanup.add("screen-on setting put back", lambda: adb.restore_stay_on(stay))
            if camera is not None and keep_computer_awake(True):
                # the screenshots read Unity's window off the screen: a locked or sleeping PC gives none
                cleanup.add("this computer may sleep again", lambda: keep_computer_awake(False))
            cleanup.add("blocking proxy stopped, phone proxy put back", lambda: ctx.proxy and ctx.proxy.stop())
            cleanup.add("traffic reader stopped, phone proxy put back", lambda: ctx.traffic and ctx.traffic.stop())
            if player is not None:
                cleanup.add("Game Probe stopped", lambda: player.stop(grace=20))
            if player is None and cfg.driver in ("auto", "hook"):
                prop = cfg.hook["enable_prop"]
                adb.setprop(prop, "1")
                cleanup.add(f"reset {prop}", lambda: adb.setprop(prop, ""))
            for i, (key, title, fn) in enumerate(todo, 1):
                if resume and state.step_status(key) == PASS:
                    say(f"[{i}/{len(todo)}] {title}: passed before, skipped")
                    continue
                say(f"[{i}/{len(todo)}] {title}")
                state.begin_step(key)
                r = StepRun(key, title)
                r.on_change = lambda run_: progress(state, run_)
                progress(state, r, force=True)
                aborted = None
                try:
                    fn(ctx, r)
                except STEP_ERRORS as e:
                    r.fail(str(e))
                except AdbError as e:
                    r.fail(str(e))
                    aborted = f"adb: {e}"
                r.ended = time.time()
                state.data.pop("current", None)
                state.record_step(r.to_json())
                state.data["meta"]["driver_used"] = sorted(driver.used)
                state.save()
                say(f"      {r.status}" + (f": {r.error or r.skipped}" if r.error or r.skipped else ""))
                if aborted:
                    state.data["aborted"] = aborted
                    break
    except (KeyboardInterrupt, SystemExit):
        state.data["interrupted"] = True
        say("Interrupted: device reset, writing the summary.")
    finally:
        state.data["cleanup"] = cleanup.ran
        finish(state)
    word, passed, counted, _ = overall(state.data)
    say(f"{word}: {passed} of {counted} checks passed. Summary: {state.folder / 'summary.md'}")
    if state.data.get("interrupted"):
        return 130, state
    return (0 if word == PASS else 1), state
