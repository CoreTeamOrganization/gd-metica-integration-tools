"""Raw `adb logcat -v threadtime` capture, one file per app session.

A session is one app launch. Every line the device prints goes to the file
untouched; checks only count lines from the app's own processes. The process
id changes on every relaunch, so ids are polled during the session and kept
(old ones too: a line from the process just replaced is still this app's).
Lines are matched against the id set at check time, so a new process's first
lines — logged before its id could be read — are still counted.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from metica_qa.patterns import Pattern

# "11-28 14:30:01.234  1234  1260 W Monetization: [SDK] Session Count : 1"
THREADTIME = re.compile(r"^\s*(\d\d-\d\d)\s+(\d\d:\d\d:\d\d\.\d{3})\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+"
                        r"([^:]*?)\s*:\s?(.*)$")

NEVER_STARTED_AFTER = 30.0   # s without any app process: stop waiting
DIED_AFTER = 8.0             # s without a process after having one: the app is gone


@dataclass
class LogLine:
    lineno: int        # 1-based line in the raw file
    date: str
    time: str
    pid: str
    tid: str
    level: str
    tag: str
    msg: str
    raw: str

    @property
    def stamp(self) -> str:
        return f"{self.date} {self.time}"


def parse_line(raw: str, lineno: int) -> Optional[LogLine]:
    m = THREADTIME.match(raw)
    if not m:
        return None
    return LogLine(lineno, m.group(1), m.group(2), m.group(3), m.group(4), m.group(5),
                   m.group(6).strip(), m.group(7), raw)


def read_file(path: Path) -> list[LogLine]:
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for i, raw in enumerate(f, 1):
            ln = parse_line(raw.rstrip("\r\n"), i)
            if ln:
                out.append(ln)
    return out


Found = tuple[LogLine, re.Match]
Where = Optional[Callable[[re.Match], bool]]


def find(lines: list[LogLine], pattern: Pattern, where: Where = None) -> list[Found]:
    out = []
    for ln in lines:
        m = pattern.match(ln.tag, ln.msg)
        if m and (where is None or where(m)):
            out.append((ln, m))
    return out


class LogSession:
    def __init__(self, adb, label: str, path: Path, poll: float = 2.0):
        self.adb = adb
        self.label = label
        self.path = Path(path)
        self.poll = poll
        self.lines: list[LogLine] = []
        self.pids: set[str] = set()
        self.main: Optional[str] = None       # "AppLovin" / "Metica" once the app said so
        self.camera_pid = ""                  # the process the Logcat window follows for this session
        self.camera_error = ""
        self.started = 0.0
        self.ended = 0.0
        self.raw_count = 0
        self.error = ""
        self._last_alive = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._proc = None
        self._file = None
        self._pump_thread: Optional[threading.Thread] = None
        self._pid_thread: Optional[threading.Thread] = None

    # -- lifecycle --
    def start(self) -> "LogSession":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self.path, "w", encoding="utf-8", errors="replace", newline="\n", buffering=1)
        self._proc = self.adb.logcat_stream()
        self.started = time.time()
        self._pump_thread = threading.Thread(target=self._pump, name=f"logcat-{self.label}", daemon=True)
        self._pump_thread.start()
        self._pid_thread = threading.Thread(target=self._watch_pids, name=f"pids-{self.label}", daemon=True)
        self._pid_thread.start()
        return self

    def stop(self) -> None:
        if self.ended:
            return
        self._stop.set()
        self.refresh_pids()
        proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        if self._pump_thread is not None:
            self._pump_thread.join(timeout=3)
        if self._pid_thread is not None:
            self._pid_thread.join(timeout=3)
        with self._lock:
            if self._file is not None:
                self._file.close()
                self._file = None
        self.ended = time.time()

    def _pump(self) -> None:
        try:
            for raw in self._proc.stdout:
                raw = raw.rstrip("\r\n")
                with self._lock:
                    if self._file is None:
                        break
                    self.raw_count += 1
                    self._file.write(raw + "\n")
                    ln = parse_line(raw, self.raw_count)
                    if ln is not None:
                        self.lines.append(ln)
        except Exception as e:  # noqa: BLE001 — a broken pipe ends the stream, not the run
            self.error = self.error or f"{type(e).__name__}: {e}"

    def _watch_pids(self) -> None:
        while not self._stop.is_set():
            self.refresh_pids()
            self._stop.wait(self.poll)

    def refresh_pids(self) -> None:
        try:
            now = self.adb.app_pids()
        except Exception as e:  # noqa: BLE001 — must not kill the poller
            self.error = f"process list: {type(e).__name__}: {e}"
            return
        with self._lock:
            self.pids |= set(now)
        if now:
            self._last_alive = time.time()

    # -- state --
    def mark(self) -> int:
        """Index for `since=`: only lines logged after this call."""
        with self._lock:
            return len(self.lines)

    def app_lines(self, since: int = 0) -> list[LogLine]:
        with self._lock:
            pids = set(self.pids)
            return [ln for ln in self.lines[since:] if ln.pid in pids]

    @property
    def ever_alive(self) -> bool:
        return self._last_alive > 0

    def died(self) -> bool:
        return self.ever_alive and time.time() - self._last_alive > DIED_AFTER

    def never_started(self) -> bool:
        return not self.ever_alive and time.time() - self.started > NEVER_STARTED_AFTER

    # -- search --
    def find(self, pattern: Pattern, since: int = 0, where: Where = None) -> list[Found]:
        return find(self.app_lines(since), pattern, where)

    def find_other_tag(self, pattern: Pattern, since: int = 0) -> list[LogLine]:
        """App lines whose text matches but whose tag is not the expected one."""
        return [ln for ln in self.app_lines(since)
                if pattern.tag is not None and ln.tag != pattern.tag and pattern.match_any_tag(ln.msg)]

    def wait_for(self, pattern: Pattern, timeout: float, count: int = 1, since: int = 0,
                 where: Where = None) -> list[Found]:
        """Lines matching `pattern`, once `count` are there or the time is up.

        Returns early, with what it has, when the app has stopped running or
        never started — waiting the full time would only hide that.
        """
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            found = self.find(pattern, since, where)
            if len(found) >= count or time.monotonic() >= deadline:
                return found
            if self.died() or self.never_started():
                self.refresh_pids()
                return self.find(pattern, since, where)
            time.sleep(0.2)

    def to_json(self) -> dict:
        return {"label": self.label, "file": self.path.name, "pids": sorted(self.pids), "main": self.main,
                "camera_pid": self.camera_pid, "camera_error": self.camera_error,
                "started": self.started, "ended": self.ended, "raw_lines": self.raw_count,
                "error": self.error}
