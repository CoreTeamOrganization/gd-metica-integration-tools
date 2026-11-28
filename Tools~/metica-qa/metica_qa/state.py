"""One run's folder and its run.json (what --resume reads).

    qa-runs/<package>/<app_version>/<YYYYmmdd-HHMMSS>/
        run.json              steps, checks, sessions, planned screenshots
        logcat_01_fresh.txt   raw `adb logcat -v threadtime`, one per session
        01_admob.png …        screenshots (build step 2 on)
        summary.md
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from metica_qa import __version__

FILE = "run.json"
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")

PENDING_CAMERA = "pending: Logcat Camera comes in build step 2"
PENDING_DASHBOARD = "pending: dashboard capture comes in build step 4"


def safe(name: str) -> str:
    return _UNSAFE.sub("_", name).strip("_") or "unknown"


class RunState:
    def __init__(self, folder: Path, data: dict):
        self.folder = Path(folder)
        self.data = data
        self._live: dict[int, object] = {}     # index in sessions → LogSession still being written

    # -- create / load --
    @classmethod
    def create(cls, out: Path, package: str, app_version: str, meta: dict) -> "RunState":
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        folder = Path(out) / safe(package) / safe(app_version or "unknown") / stamp
        n = 1
        while folder.exists():
            n += 1
            folder = folder.with_name(f"{stamp}-{n}")
        folder.mkdir(parents=True)
        data = {"tool": f"metica-qa {__version__}", "created": datetime.now().astimezone().isoformat(),
                "meta": meta, "steps": {}, "sessions": [], "shots": []}
        st = cls(folder, data)
        st.save()
        return st

    @classmethod
    def load(cls, folder: Path) -> "RunState":
        folder = Path(folder)
        path = folder / FILE
        if not path.is_file():
            raise FileNotFoundError(f"No {FILE} in {folder}")
        return cls(folder, json.loads(path.read_text(encoding="utf-8")))

    @staticmethod
    def latest(out: Path, package: str) -> Optional[Path]:
        runs = sorted((Path(out) / safe(package)).glob(f"*/*/{FILE}"), key=lambda p: p.stat().st_mtime)
        return runs[-1].parent if runs else None

    def save(self) -> None:
        doc = dict(self.data)
        doc["sessions"] = self.sessions()
        tmp = self.folder / (FILE + ".tmp")
        tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.folder / FILE)

    # -- sessions --
    def sessions(self) -> list[dict]:
        out = []
        for i, s in enumerate(self.data["sessions"]):
            live = self._live.get(i)
            out.append(live.to_json() if live is not None else s)
        return out

    def session_path(self, label: str) -> Path:
        n = len(self.data["sessions"]) + 1
        return self.folder / f"logcat_{n:02d}_{safe(label)}.txt"

    def add_session(self, session) -> None:
        self.data["sessions"].append(session.to_json())
        self._live[len(self.data["sessions"]) - 1] = session

    # -- screenshots --
    def _next_shot_number(self) -> int:
        nums = [s["n"] for s in self.data["shots"]]
        return max(nums, default=0) + 1

    def shot(self, step: str, name: str, *, session_file: Optional[str], filter: Optional[str],
             proof: list[dict], kind: str = "logcat", status: str = PENDING_CAMERA) -> dict:
        n = self._next_shot_number()
        entry = {"n": n, "file": f"{n:02d}_{safe(name)}.png", "step": step, "kind": kind,
                 "session": session_file, "filter": filter, "proof": proof, "status": status}
        self.data["shots"].append(entry)
        return entry

    # -- steps --
    def begin_step(self, key: str) -> None:
        """A step that runs again replaces its earlier screenshots and result."""
        self.data["shots"] = [s for s in self.data["shots"] if s["step"] != key]
        self.data["steps"].pop(key, None)

    def record_step(self, result: dict) -> None:
        self.data["steps"][result["key"]] = result
        self.data["updated"] = time.time()

    def step_status(self, key: str) -> Optional[str]:
        s = self.data["steps"].get(key)
        return s["status"] if s else None
