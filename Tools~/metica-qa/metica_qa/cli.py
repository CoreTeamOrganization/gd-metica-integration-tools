"""metica-qa command line.

    metica-qa run --package <package> --drive "<Google Drive link>" [--device R58M…] [--steps applovin,admob] [--resume]
    metica-qa camera-selftest --package <package> --device R58M… [--search "as main"]
    metica-qa check logcat.txt [--pid 1234]
    metica-qa ui                                  the tool's page: Drive link, phone, Start
    metica-qa dashboard-login --package <package>
    metica-qa devices
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from datetime import datetime

from metica_qa import __version__
from metica_qa.adb import AdbError, find_adb, list_devices
from metica_qa.camera_client import DEFAULT_URL, Camera, CameraError, row_of
from metica_qa.config import DRIVERS, Config, ConfigError, parse_networks
from metica_qa.steps import KEYS

GAMES = Path(__file__).resolve().parents[1] / "games"


def say(msg: str) -> None:
    print(msg, flush=True)


def _config(args) -> Config:
    path = Path(args.config) if args.config else None
    if path is None and args.package:
        guess = GAMES / f"{args.package}.yaml"
        path = guess if guess.is_file() else None
    if path is None and not args.package:
        raise ConfigError("Give --config games/<package>.yaml (or --package <name>).")
    overrides = {"apk": str(Path(args.apk).expanduser().resolve()) if getattr(args, "apk", None) else None,
                 "drive": getattr(args, "drive", None), "driver": getattr(args, "driver", None)}
    if getattr(args, "networks", None):
        import json
        try:
            overrides.update(parse_networks(json.loads(args.networks)))
        except ValueError as e:
            raise ConfigError(f"--networks is not JSON: {e}") from e
    if path is None:
        overrides["package"] = args.package
    cfg = Config.load(path, overrides)
    if args.package and cfg.package != args.package:
        raise ConfigError(f"--package {args.package} but {path} is for {cfg.package}")
    return cfg


def cmd_run(args) -> int:
    from metica_qa.runner import RunError, run
    try:
        cfg = _config(args)
        steps = [s.strip() for s in args.steps.split(",") if s.strip()] if args.steps else None
        if cfg.apk and not Path(cfg.apk).is_file() and not args.no_install and not args.resume:
            raise ConfigError(f"APK not found: {cfg.apk}")
        camera = None if args.no_camera else Camera(args.camera)
        if args.metica_on or args.resume or args.no_install:
            confirm = None
        elif not sys.stdin.isatty():
            raise ConfigError("Without a terminal, turn Metica on in Remote Config first and pass --metica-on.")
        else:
            confirm = lambda text: input(f">> {text} ")  # noqa: E731
        code, _ = run(cfg, serial=args.device, steps=steps, resume=args.resume, out=Path(args.out),
                      install=not args.no_install, camera=camera, confirm=confirm, say=say)
        return code
    except (ConfigError, ValueError, RunError, AdbError, CameraError) as e:
        say(f"error: {e}")
        return 2


def cmd_camera_selftest(args) -> int:
    """Drive the Logcat window once on the running app and save one screenshot to look at."""
    from metica_qa.adb import Adb
    from metica_qa.logcat import parse_line
    from metica_qa.runner import RunError, adb_path, pick_serial, start_camera
    try:
        cfg = _config(args)
        cam = Camera(args.camera)
        info = cam.probe()
        say(f"Logcat Camera: Android Logcat {info.get('packageVersion')}, Unity {info.get('unityVersion')} "
            f"({info.get('platform')}), pixelsPerPoint {info.get('pixelsPerPoint')}")
        path = adb_path(cfg, info.get("adbPath", ""), say)
        adb = Adb(path, pick_serial(path, args.device), cfg.package, cfg.data.get("validator_path"))
        adb.ensure_connected()
        start_camera(cam, adb, say)
        pid = adb.main_pid()
        if not pid:
            raise RunError(f"{cfg.package} is not running on {adb.serial}. Start the game, then run this again.")
        cam.select_process(cfg.package, int(pid))
        say(f"Window: device {adb.serial}, process {cfg.package} ({pid}), search {args.search!r}")
        cam.set_filter(args.search)
        raw = adb.run("logcat", "-d", "-v", "threadtime", f"--pid={pid}", timeout=60).stdout or ""
        lines = [ln for ln in (parse_line(x, i) for i, x in enumerate(raw.splitlines(), 1))
                 if ln and args.search.lower() in ln.msg.lower()]
        if lines:
            cam.highlight([row_of(lines[-1])])
            say(f"Selected: {lines[-1].raw.strip()}")
        else:
            say(f"No line of process {pid} contains {args.search!r}: nothing to select.")
        out = Path(args.out).resolve() / f"camera-selftest-{datetime.now():%Y%m%d-%H%M%S}.png"
        res = cam.capture(out)
        say(f"Saved {out} ({res.get('width')}x{res.get('height')} px, scale {res.get('scale')}, "
            f"window {'docked' if res.get('docked') else 'floating'})")
        for box in res.get("rows") or []:
            say(f"  selected row {box['index']}: y {box['y']:.0f}, height {box['height']:.0f} pt, "
                f"{'visible' if box['visible'] else 'NOT visible'}")
        say("Open the PNG: it must show the Logcat window with the device, the process, the search text "
            "and the selected row, and nothing covering it.")
        return 0
    except (ConfigError, RunError, AdbError, CameraError) as e:
        say(f"error: {e}")
        return 2


def cmd_dashboard_login(args) -> int:
    from metica_qa.dashboard import DashboardError, login
    try:
        cfg = _config(args)
        state = login(cfg, lambda: input(">> Log in to Metica in the browser that opened, open the Integration "
                                         "testing page, then press Enter here. "))
    except (ConfigError, DashboardError) as e:
        say(f"error: {e}")
        return 2
    say(f"Saved the Metica login to {state} (keep it out of git).")
    return 0


def cmd_ui(args) -> int:
    from metica_qa.ui.server import serve
    serve(Path(args.out), args.port, None if args.no_camera else args.camera, args.adb, not args.no_browser)
    return 0


def cmd_scan(args) -> int:
    from metica_qa import apkinfo
    try:
        s = apkinfo.scan(Path(args.apk))
    except (apkinfo.ApkError, OSError) as e:
        say(f"error: {e}")
        return 2
    say(f"{s['package']} {s.get('version_name')} ({s.get('version_code')}), GD SDK {s.get('gdsdk') or '?'}")
    say(f"  runs on its own: {'no (base of a Play split install)' if s['split_base'] else 'yes'}"
        f"  ·  PairIP: {'yes' if s['pairip'] else 'no'}")
    for k, v in (s.get("literals") or {}).items():
        say(f"  {'yes' if v else 'NO '}  {apkinfo.LITERALS[k]}")
    errors, warnings = apkinfo.problems(s)
    for e in errors:
        say(f"error: {e}")
    for w in warnings:
        say(f"warning: {w}")
    return 1 if errors else 0


def cmd_check(args) -> int:
    from metica_qa.checks import check_file
    path = Path(args.logfile)
    if not path.is_file():
        say(f"error: no file {path}")
        return 2
    rep = check_file(path, set(args.pid) if args.pid else None)
    scope = f"pids {', '.join(args.pid)}" if args.pid else "all processes (pass --pid to keep only the game's)"
    say(f"{path.name}: {rep['lines']} lines, {scope}")
    for row in rep["rows"]:
        pat = row["pattern"]
        if row["count"]:
            first = row["first"]
            say(f"  FOUND  ×{row['count']:<3} {pat.text}\n           {first.raw.strip()}  (line {first.lineno})")
        else:
            hint = ""
            if row["other_tag"] is not None:
                hint = f"   ← text found under tag '{row['other_tag'].tag}', expected '{pat.tag}'" \
                       f" (line {row['other_tag'].lineno})"
            say(f"  ----        {pat.text}{hint}")
    for k, v in rep["versions"].items():
        say(f"  version {k}: {v}")
    if rep["flags"]:
        say("  flags:")
        for f in rep["flags"]:
            times = f" ×{f['count']}" if f["count"] > 1 else ""
            say(f"    {f['level']} {f['tag']}: {f['msg'][:160]}{times} (line {f['ref']['line']})")
    return 0


def cmd_devices(args) -> int:
    try:
        adb = find_adb(args.adb)
        devs = list_devices(adb)
    except AdbError as e:
        say(f"error: {e}")
        return 2
    if not devs:
        say("No devices.")
    for serial, state in devs:
        say(f"{serial}\t{state}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="metica-qa", description="Metica integration QA for GD SDK games.")
    ap.add_argument("--version", action="version", version=f"metica-qa {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the QA steps on a device")
    r.add_argument("--config", help="per-game YAML (games/<package>.yaml)")
    r.add_argument("--package", help="package name; finds games/<package>.yaml when --config is not given")
    r.add_argument("--apk", help="APK file to install first (overrides `apk:` in the config)")
    r.add_argument("--drive", help="Google Drive link to the APK, shared as \"Anyone with the link\"")
    r.add_argument("--metica-on", action="store_true",
                   help="Metica is already on in Firebase Remote Config: do not ask")
    r.add_argument("--device", help="adb serial (default: the only device attached)")
    r.add_argument("--steps", help=f"comma list from: {','.join(KEYS)} (default: all)")
    r.add_argument("--resume", nargs="?", const=True, default=None, metavar="RUN_DIR",
                   help="continue the latest run for this package (or RUN_DIR); passed steps are skipped")
    r.add_argument("--driver", choices=DRIVERS, help="how ads are shown (overrides the config)")
    r.add_argument("--networks", metavar="JSON",
                   help='ad formats per network, as the page sends them: {"networks": {"admob": [...], "applovin": '
                        '[...], "metica": [...]}, "metica_follows_applovin": true} (overrides the config)')
    r.add_argument("--no-install", action="store_true", help="use the app already on the device")
    r.add_argument("--out", default="qa-runs", help="output root (default: ./qa-runs)")
    r.add_argument("--camera", default=DEFAULT_URL, help=f"Logcat Camera URL (default {DEFAULT_URL})")
    r.add_argument("--no-camera", action="store_true", help="log checks only, no Logcat window screenshots")
    r.set_defaults(fn=cmd_run)

    cs = sub.add_parser("camera-selftest", help="one Logcat window screenshot of the running app, to check the camera")
    cs.add_argument("--config", help="per-game YAML")
    cs.add_argument("--package", help="package name (finds games/<package>.yaml)")
    cs.add_argument("--device", help="adb serial (default: the only device attached)")
    cs.add_argument("--search", default="as main", help="text typed into the window's search field")
    cs.add_argument("--camera", default=DEFAULT_URL, help=f"Logcat Camera URL (default {DEFAULT_URL})")
    cs.add_argument("--out", default=".", help="folder for the PNG (default: here)")
    cs.set_defaults(fn=cmd_camera_selftest, apk=None, driver=None)

    sc = sub.add_parser("scan", help="what an APK can do before it is installed (runs nothing in it)")
    sc.add_argument("apk")
    sc.set_defaults(fn=cmd_scan)

    c = sub.add_parser("check", help="run every log check on a saved raw logcat file")
    c.add_argument("logfile")
    c.add_argument("--pid", action="append", help="only lines from this process id (repeatable)")
    c.set_defaults(fn=cmd_check)

    u = sub.add_parser("ui", help="the tool's page on http://localhost:3300")
    u.add_argument("--out", default="qa-runs", help="output root (default: ./qa-runs)")
    u.add_argument("--port", type=int, default=3300)
    u.add_argument("--camera", default=DEFAULT_URL, help=f"Logcat Camera URL (default {DEFAULT_URL})")
    u.add_argument("--no-camera", action="store_true")
    u.add_argument("--adb", help="path to adb")
    u.add_argument("--no-browser", action="store_true", help="do not open the browser")
    u.set_defaults(fn=cmd_ui)

    dl = sub.add_parser("dashboard-login", help="log in to the Metica dashboard once; the login is saved")
    dl.add_argument("--config", help="per-game YAML")
    dl.add_argument("--package", help="package name (finds games/<package>.yaml)")
    dl.set_defaults(fn=cmd_dashboard_login)

    d = sub.add_parser("devices", help="list attached devices")
    d.add_argument("--adb", help="path to adb")
    d.set_defaults(fn=cmd_devices)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
