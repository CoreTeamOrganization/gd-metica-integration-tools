"""metica-qa command line.

    metica-qa run --config games/<package>.yaml --apk game.apk --device R58M… [--steps remote,admob] [--resume]
    metica-qa check logcat.txt [--pid 1234]
    metica-qa devices
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from metica_qa import __version__
from metica_qa.adb import AdbError, find_adb, list_devices
from metica_qa.config import DRIVERS, Config, ConfigError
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
    overrides = {"apk": str(Path(args.apk).expanduser().resolve()) if args.apk else None,
                 "driver": args.driver}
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
        code, _ = run(cfg, serial=args.device, steps=steps, resume=args.resume, out=Path(args.out),
                      install=not args.no_install, say=say)
        return code
    except (ConfigError, ValueError, RunError, AdbError) as e:
        say(f"error: {e}")
        return 2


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
    r.add_argument("--apk", help="APK to install first (overrides `apk:` in the config)")
    r.add_argument("--device", help="adb serial (default: the only device attached)")
    r.add_argument("--steps", help=f"comma list from: {','.join(KEYS)} (default: all). "
                                   "fresh runs first whenever admob, applovin or remote is picked")
    r.add_argument("--resume", nargs="?", const=True, default=None, metavar="RUN_DIR",
                   help="continue the latest run for this package (or RUN_DIR); passed steps are skipped")
    r.add_argument("--driver", choices=DRIVERS, help="how ads are shown (overrides the config)")
    r.add_argument("--no-install", action="store_true", help="use the app already on the device")
    r.add_argument("--out", default="qa-runs", help="output root (default: ./qa-runs)")
    r.set_defaults(fn=cmd_run)

    c = sub.add_parser("check", help="run every log check on a saved raw logcat file")
    c.add_argument("logfile")
    c.add_argument("--pid", action="append", help="only lines from this process id (repeatable)")
    c.set_defaults(fn=cmd_check)

    d = sub.add_parser("devices", help="list attached devices")
    d.add_argument("--adb", help="path to adb")
    d.set_defaults(fn=cmd_devices)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
