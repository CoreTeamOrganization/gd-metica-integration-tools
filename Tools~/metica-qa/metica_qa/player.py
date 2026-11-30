"""Who plays the game in a check, and how the tool knows it is done.

ProbePlayer: Game Probe (Claude) plays through Game Probe's own act.js, with our ad goals as its job. The tool
watches the log and ends the run (endedAt in session.json) once every goal has its lines.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from metica_qa import siblings
from metica_qa.patterns import Pattern

HERE = Path(__file__).resolve().parent
LAUNCHER = HERE / "probe" / "run_probe.mjs"
GOAL = HERE / "probe" / "goal.md"
PRIVACY = HERE / "probe" / "privacy.md"   # first launch after pm clear: accept the privacy policy
NAMES = {"banner": "banner", "interstitial": "interstitial", "rewarded": "rewarded ad", "mrec": "MREC",
         "app_open": "app open ad"}


@dataclass
class Goal:
    fmt: str
    pattern: Pattern
    count: int = 1
    where: Optional[Callable] = None
    label: str = ""
    found: list = field(default_factory=list)
    problem: str = ""     # why it is still missing after play

    def text(self) -> str:
        n = NAMES.get(self.fmt, self.fmt)
        return f"- {self.count} × {n}" if self.count > 1 else f"- 1 {n}"


class PlayerError(RuntimeError):
    pass


def claude_exe() -> Optional[str]:
    """The Claude Code CLI as a file Node's execFile can start.

    On Windows npm puts claude.cmd / claude.ps1 shims on PATH; execFile cannot run those (no shell), and Game
    Probe then says Claude Code is not installed. The real program is the package's bin/claude.exe (or the native
    installer's claude.exe). Game Probe uses CLAUDE_PATH first."""
    import os
    if os.environ.get("CLAUDE_PATH"):
        return os.environ["CLAUDE_PATH"]
    found = shutil.which("claude")
    if not found:
        return None
    p = Path(found)
    if p.suffix.lower() == ".exe" or (p.suffix == "" and os.name != "nt"):
        return str(p)
    for exe in (p.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe",
                Path.home() / ".local" / "bin" / "claude.exe"):
        if exe.is_file():
            return str(exe)
    return shutil.which("claude.exe")


class ProbePlayer:
    kind = "probe"

    def __init__(self, cfg, adb, folder: Path, say: Callable[[str], None] = print):
        self.cfg = cfg
        self.adb = adb
        # absolute: the launcher runs in Game Probe's folder, so a relative run folder (qa-runs\...) points nowhere
        self.folder = Path(folder).resolve()
        self.say = say
        self.probe_dir = siblings.require("gd-game-probe", cfg.opt("probe_path"), "Game Probe plays the game")
        self.node = shutil.which("node")
        if not self.node:
            raise PlayerError("Node.js 20+ is needed for Game Probe (node was not found on PATH).")
        if not (self.probe_dir / "node_modules").is_dir():
            raise PlayerError(f"Game Probe's packages are not installed: run `npm install` in {self.probe_dir}.")
        self.proc: Optional[subprocess.Popen] = None
        self.dir: Optional[Path] = None
        self.started = 0.0

    @staticmethod
    def available(cfg) -> bool:
        p = siblings.find("gd-game-probe", cfg.opt("probe_path"))
        return bool(p and shutil.which("node") and (p / "node_modules").is_dir())

    def start(self, key: str, goals: list[Goal], admap_text: str, minutes: float, template: Path = GOAL) -> Path:
        n = 1
        d = self.folder / "play" / key
        while d.exists():
            n += 1
            d = self.folder / "play" / f"{key}_{n}"
        d.mkdir(parents=True)
        goal = (Path(template).read_text(encoding="utf-8")
                .replace("{{TITLE}}", self.cfg.name).replace("{{PKG}}", self.cfg.package)
                .replace("{{GOALS}}", "\n".join(g.text() for g in goals))
                .replace("{{ADMAP}}", admap_text + "\n" if admap_text else ""))
        (d / "goal.md").write_text(goal, encoding="utf-8")
        log = open(d / "player.log", "w", encoding="utf-8")
        args = [self.node, str(LAUNCHER), "--probe", str(self.probe_dir), "--dir", str(d), "--serial", self.adb.serial,
                "--package", self.cfg.package, "--title", self.cfg.name, "--minutes", str(int(round(minutes))),
                "--model", self.cfg.data.get("probe_model") or "sonnet", "--goal", str(d / "goal.md")]
        import os
        env = dict(os.environ)
        exe = claude_exe()
        if exe:
            env["CLAUDE_PATH"] = exe
        self.proc = subprocess.Popen(args, cwd=str(self.probe_dir), stdout=log, stderr=subprocess.STDOUT,
                                     start_new_session=True, env=env)
        self.dir = d
        self.started = time.time()
        self.say(f"  Game Probe is playing ({int(round(minutes))} min at most): {d.relative_to(self.folder)}")
        return d

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def error(self) -> str:
        if self.dir is None:
            return ""
        lines = (self.dir / "player.log").read_text(encoding="utf-8", errors="replace").splitlines()
        for line in reversed(lines):
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("error"):
                return str(msg["error"])
        code = self.proc.poll() if self.proc is not None else None
        if code not in (None, 0):
            # the launcher crashed before it could print a JSON error (a Node exception): its own words
            said = next((ln.strip() for ln in lines if ln.strip().startswith(("Error", "TypeError", "SyntaxError"))),
                        next((ln.strip() for ln in reversed(lines) if ln.strip()), ""))
            return f"the Game Probe launcher exited with code {code}: {said[:300]} (see {self.dir / 'player.log'})"
        return ""

    def stop(self, grace: float = 90) -> None:
        """Ask Claude to stop (act.js answers done from now on), then make sure the launcher has ended."""
        if self.dir is not None:
            sf = self.dir / "session.json"
            try:
                s = json.loads(sf.read_text(encoding="utf-8"))
                if not s.get("endedAt"):
                    s["endedAt"] = int(time.time() * 1000)
                    sf.write_text(json.dumps(s, indent=2), encoding="utf-8")
            except (OSError, ValueError):
                pass
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.proc.kill()

    def actions(self) -> list[dict]:
        """act.js's log of this run: {t (s since start), cmd, ...}."""
        if self.dir is None:
            return []
        f = self.dir / "actions.jsonl"
        out = []
        if f.is_file():
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
        return out

    def started_at(self) -> float:
        """Epoch seconds the play budget started (session.json startedAt)."""
        try:
            return json.loads((self.dir / "session.json").read_text(encoding="utf-8"))["startedAt"] / 1000
        except (OSError, ValueError, KeyError, TypeError):
            return self.started
