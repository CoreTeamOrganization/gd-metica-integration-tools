"""The real Adjust requests, through gd-analytics-autopilot's traffic capture (its own scripts, run as they are).

    engine/prep_android.py   a test copy of the game with the capture certificate built in; installs it
                             (data starts empty; reused when the installed copy already has it)
    engine/wire.py           the proxy that decrypts only Adjust and Metica hosts; one HAR entry per request
                             (request and response) per line in our run folder

The phone's traffic goes to it over the USB cable (adb reverse + global http_proxy 127.0.0.1:<port>), put back after.
Both scripts need mitmproxy in this Python; prep_android.py also needs Java, apktool and the Android build-tools.
"""

from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from metica_qa import siblings
from metica_qa.proxy import route, unroute


class TrafficError(RuntimeError):
    pass


def _lines(proc: subprocess.Popen, q: "queue.Queue") -> None:
    for raw in proc.stdout:
        q.put(raw.rstrip("\n"))
    q.put(None)


class Traffic:
    def __init__(self, cfg, adb, folder: Path, say: Callable[[str], None] = print):
        self.cfg = cfg
        self.adb = adb
        self.say = say
        self.root = siblings.require("gd-analytics-autopilot", cfg.opt("autopilot_path"),
                                     "its test copy and traffic capture read the Adjust requests")
        self.engine = self.root / "engine"
        self.port = int(cfg.data.get("wire_port") or 9092)
        self.out = Path(folder) / "adjust_wire.jsonl"
        self.proc: Optional[subprocess.Popen] = None
        self.routed = False
        self.prepare_note = ""

    def _py(self, *args: str, **kw) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, *args], cwd=str(self.engine), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **kw)

    def check(self) -> None:
        p = self._py(str(self.engine / "prep_android.py"), "--check")
        out, _ = p.communicate(timeout=120)
        try:
            missing = json.loads(out.strip().splitlines()[-1]).get("missing") or []
        except (ValueError, IndexError):
            raise TrafficError(f"gd-analytics-autopilot's prep_android.py could not run: {out.strip()[-300:]}") from None
        if missing:
            raise TrafficError("The test copy needs " + ", ".join(missing) + ". Open GD Analytics Autopilot once with "
                               "\"Also read what the game sends\" on (it downloads them), or install them.")

    def prepare(self) -> None:
        """Make or reuse the test copy. The game's data starts empty when a new copy is installed."""
        p = self._py(str(self.engine / "prep_android.py"), "--adb", self.adb.path, "--serial", self.adb.serial,
                     "--package", self.cfg.package)
        last = None
        for raw in p.stdout:
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if msg.get("progress"):
                self.say(f"  test copy: {msg['progress']}")
            else:
                last = msg
        p.wait(timeout=60)
        if not last or not last.get("ok"):
            raise TrafficError(f"The game's test copy could not be made: {(last or {}).get('error') or 'stopped'}")
        self.prepare_note = "reused the copy already installed" if last.get("already") else "new copy installed, data starts empty"
        for w in last.get("warnings") or []:
            self.say(f"  test copy: {w}")

    def start(self, timeout: float = 60) -> None:
        self.proc = self._py(str(self.engine / "wire.py"), "--out", str(self.out), "--port", str(self.port),
                             stdin=subprocess.PIPE)
        q: "queue.Queue" = queue.Queue()
        threading.Thread(target=_lines, args=(self.proc, q), daemon=True).start()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                line = q.get(timeout=1)
            except queue.Empty:
                continue
            if line is None:
                break
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("ready"):
                self.port = int(msg.get("port") or self.port)
                threading.Thread(target=lambda: [None for _ in iter(q.get, None)], daemon=True).start()
                return
            if msg.get("error"):
                self.stop()
                raise TrafficError(f"The traffic reader could not start: {msg['error']}")
        self.stop()
        raise TrafficError("The traffic reader did not start in time.")

    def route(self) -> None:
        route(self.adb, self.port)
        self.routed = True

    def unroute(self) -> None:
        if self.routed:
            self.routed = False
            unroute(self.adb, self.port)

    def stop(self) -> None:
        self.unroute()
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            try:
                p.stdin.close()   # wire.py stops when stdin closes
                p.wait(timeout=10)
            except Exception:  # noqa: BLE001
                p.kill()

    def entries(self) -> list[dict]:
        out = []
        if self.out.is_file():
            for line in self.out.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
        return out
