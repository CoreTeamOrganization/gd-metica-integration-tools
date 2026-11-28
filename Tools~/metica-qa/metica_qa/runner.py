"""One run: install, then each step in order, then summary.md — and the device
reset afterwards however the run ends."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Optional

from metica_qa import checks
from metica_qa.adb import Adb, AdbError, find_adb, list_devices
from metica_qa.cleanup import Cleanup
from metica_qa.config import Config
from metica_qa.driver import Driver, DriverError
from metica_qa.logcat import read_file
from metica_qa.state import RunState
from metica_qa.steps import STEPS, resolve
from metica_qa.steps.base import PASS, Context, StepError, StepRun
from metica_qa.summary import overall, render
from metica_qa.validator_lib import ValidatorMissing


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


def make_adb(cfg: Config, serial: Optional[str]) -> Adb:
    path = find_adb(cfg.data.get("adb"))
    return Adb(path, pick_serial(path, serial), cfg.package, cfg.data.get("validator_path"))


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
        adb: Optional[Adb] = None, say: Callable[[str], None] = print) -> tuple[int, Optional[RunState]]:
    """Returns (exit code, state). 0 = every step that ran passed."""
    keys = resolve(steps)
    try:
        adb = adb or make_adb(cfg, serial)
        adb.dl          # fail now, not mid-run, if the validator checkout is missing
        adb.ensure_connected()
    except (AdbError, ValidatorMissing) as e:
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
    else:
        if install and cfg.apk:
            say(f"Installing {cfg.apk}")
            adb.install(cfg.apk)
        elif not adb.is_installed():
            raise RunError(f"{cfg.package} is not installed on the device; pass --apk.")
        name, code = adb.app_version()
        meta = {"package": cfg.package, "name": cfg.name, "app_version": name, "version_code": code,
                "apk": cfg.apk, "config": str(cfg.path) if cfg.path else None, "driver": cfg.driver,
                "device": adb.device_info(), "started": time.time(), "steps": keys}
        state = RunState.create(out, cfg.package, name, meta)
        say(f"Run folder: {state.folder}")

    driver = Driver(adb, cfg, say)
    ctx = Context(adb, cfg, driver, state, say)
    todo = [(k, t, fn) for k, t, fn in STEPS if k in keys]
    cleanup = Cleanup(say)
    try:
        with cleanup:
            cleanup.add("stop log capture", ctx.end_session)
            cleanup.add(f"reset {cfg.test_user_prop}", lambda: adb.setprop(cfg.test_user_prop, ""))
            if cfg.driver in ("auto", "hook"):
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
                aborted = None
                try:
                    fn(ctx, r)
                except (StepError, DriverError) as e:
                    r.fail(str(e))
                except AdbError as e:
                    r.fail(str(e))
                    aborted = f"adb: {e}"
                r.ended = time.time()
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
    say(f"{word}: {passed} of {counted} steps passed. Summary: {state.folder / 'summary.md'}")
    if state.data.get("interrupted"):
        return 130, state
    return (0 if word == PASS else 1), state
