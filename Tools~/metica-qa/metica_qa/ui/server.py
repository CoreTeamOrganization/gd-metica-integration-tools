"""The tool's page: http://localhost:3300 (metica-qa ui).

Setup (Drive link, phone) → download and install → "turn Metica on, then Continue" → the run, live → results.
The run itself is `metica-qa run` in a child process (the same code as the command line); the page reads its
run.json, progress.log, screenshots and Game Probe's latest phone frame. Stop sends Ctrl+C / Ctrl+Break, so the
run's cleanup puts the phone back.
"""

from __future__ import annotations

import json
import mimetypes
import os
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse

from metica_qa import apkinfo, drive
from metica_qa.adb import Adb, AdbError, find_adb, list_devices
from metica_qa.config import Config, ConfigError, parse_networks, save_networks
from metica_qa.steps import STEPS

HERE = Path(__file__).resolve().parent
GAMES = HERE.parents[1] / "games"
PORT = 3300
IMG = (".png", ".jpg", ".jpeg")


class Ui:
    def __init__(self, out: Path, camera_url: Optional[str], adb_path: Optional[str]):
        self.out = Path(out).resolve()
        self.camera_url = camera_url
        self.adb_path = adb_path
        self.lock = threading.Lock()
        self.phase = "setup"          # setup, installing, confirm, running, done, error
        self.message = ""
        self.info: dict = {}          # package, version, device, apk
        self.folder: Optional[Path] = None
        self.proc: Optional[subprocess.Popen] = None
        self.log: deque = deque(maxlen=400)
        self.started = 0.0

    # -- helpers --
    def say(self, msg: str) -> None:
        with self.lock:
            self.log.append(f"{time.strftime('%H:%M:%S')} {msg}")

    def adb(self) -> str:
        return find_adb(self.adb_path)

    def devices(self) -> list[dict]:
        try:
            path = self.adb()
            out = []
            for serial, state in list_devices(path):
                model = ""
                if state == "device":
                    model = Adb(path, serial, "x").getprop("ro.product.model")
                out.append({"serial": serial, "state": state, "model": model})
            return out
        except AdbError as e:
            return [{"serial": "", "state": "error", "model": str(e)}]

    def config_args(self, package: str) -> list[str]:
        f = GAMES / f"{package}.yaml"
        return ["--config", str(f)] if f.is_file() else ["--package", package]

    # -- actions --
    def install(self, link: str, serial: str) -> None:
        with self.lock:
            if self.phase in ("installing", "running"):
                raise RuntimeError("Already busy.")
            self.phase, self.message, self.info, self.folder = "installing", "", {"device": serial}, None
            self.log.clear()
        threading.Thread(target=self._install, args=(link, serial), daemon=True).start()

    def _install(self, link: str, serial: str) -> None:
        try:
            self.say("Getting the build")
            apk = drive.fetch(link, self.out / "downloads", self.say)
            info = apkinfo.read(apk)
            self.say(f"  {info['package']} {info.get('version_name') or ''}")
            a = Adb(self.adb(), serial, info["package"])
            self.say(f"Installing on {serial}")
            a.install(str(apk))
            self.say("  installed")
            with self.lock:
                self.info.update(package=info["package"], version=info.get("version_name"), apk=str(apk))
                self.phase = "confirm"
        except Exception as e:  # noqa: BLE001 — shown on the page as is
            with self.lock:
                self.phase, self.message = "error", str(e)
            self.say(f"error: {e}")

    def networks(self, package: str = "") -> dict:
        """Ad formats per network: the game's saved choice, or the defaults."""
        pkg = package or self.info.get("package") or ""
        cfg = config_for(pkg) if pkg else Config.load(None, {"package": "com.example.game"})
        doc = cfg.networks()
        doc["package"] = pkg
        return doc

    def start_run(self, steps: Optional[list[str]], camera: bool, networks: Optional[dict] = None) -> None:
        with self.lock:
            if self.phase != "confirm":
                raise RuntimeError("Install the build first.")
            pkg, serial = self.info["package"], self.info["device"]
        nets_arg = []
        if networks:
            doc = parse_networks(networks)
            f = save_networks(GAMES / f"{pkg}.yaml", pkg, doc)     # remembered for this game's next run
            self.say(f"Ad formats saved for {pkg}: {f.name}")
            nets_arg = ["--networks", json.dumps(doc)]
        args = [sys.executable, "-m", "metica_qa", "run", *self.config_args(pkg), "--device", serial, "--no-install",
                "--metica-on", "--out", str(self.out), *nets_arg]
        if steps:
            args += ["--steps", ",".join(steps)]
        if not camera:
            args.append("--no-camera")
        elif self.camera_url:
            args += ["--camera", self.camera_url]
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.proc = subprocess.Popen(args, cwd=str(HERE.parents[1]), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                     creationflags=flags, start_new_session=os.name != "nt")
        with self.lock:
            self.phase, self.message, self.started = "running", "", time.time()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        for line in self.proc.stdout:
            line = line.rstrip()
            if line.startswith("Run folder: "):
                self.folder = Path(line[len("Run folder: "):]).resolve()
            self.say(line)
        code = self.proc.wait()
        with self.lock:
            self.phase = "done" if self.folder else "error"
            if not self.folder:
                self.message = "The run stopped before it started: see the log."
            self.info["exit"] = code

    def stop(self) -> None:
        p = self.proc
        if p is None or p.poll() is not None:
            return
        self.say("Stopping: the phone is being put back")
        if os.name == "nt":
            p.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            os.killpg(os.getpgid(p.pid), signal.SIGINT)

    # -- state for the page --
    def run_doc(self) -> dict:
        if not self.folder:
            return {}
        try:
            return json.loads((self.folder / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def frame(self) -> Optional[Path]:
        if not self.folder:
            return None
        best, when = None, 0.0
        for d in ("frames", "seen"):
            for f in self.folder.glob(f"play/*/{d}/*"):
                if f.suffix.lower() in IMG and f.stat().st_mtime > when:
                    best, when = f, f.stat().st_mtime
        return best

    def state(self) -> dict:
        with self.lock:
            doc = {"phase": self.phase, "message": self.message, "info": dict(self.info),
                   "log": list(self.log)[-60:], "elapsed": int(time.time() - self.started) if self.started else 0}
        doc["checks"] = [{"key": k, "title": t} for k, t, _ in STEPS]
        doc["run"] = self.run_doc()
        doc["folder"] = str(self.folder) if self.folder else None
        f = self.frame()
        doc["frame"] = f"/frame?t={int(f.stat().st_mtime * 1000)}" if f else None
        return doc


def make_handler(ui: Ui):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, default=str).encode("utf-8"))

        def _file(self, f: Path) -> None:
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if f.suffix in (".md", ".txt", ".log", ".jsonl"):
                ctype = "text/plain; charset=utf-8"
            self._send(200, f.read_bytes(), ctype)

        def do_GET(self):  # noqa: N802
            path = urlparse(self.path).path
            if path == "/":
                return self._file(HERE / "index.html")
            if path == "/api/state":
                return self._json(ui.state())
            if path == "/api/devices":
                return self._json(ui.devices())
            if path == "/api/networks":
                from urllib.parse import parse_qs
                pkg = (parse_qs(urlparse(self.path).query).get("package") or [""])[0]
                try:
                    return self._json(ui.networks(pkg))
                except ConfigError as e:
                    return self._json({"error": str(e)}, 400)
            if path == "/frame":
                f = ui.frame()
                return self._file(f) if f else self._send(404, b"{}")
            if path.startswith("/files/") and ui.folder:
                f = (ui.folder / unquote(path[len("/files/"):])).resolve()
                if ui.folder in f.parents and f.is_file():
                    return self._file(f)
            self._send(404, b'{"error":"not found"}')

        def do_POST(self):  # noqa: N802
            path = urlparse(self.path).path
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                body = {}
            try:
                if path == "/api/install":
                    ui.install(str(body.get("drive") or "").strip(), str(body.get("device") or "").strip())
                elif path == "/api/continue":
                    ui.start_run(body.get("steps") or None, bool(body.get("camera", True)), body.get("networks") or None)
                elif path == "/api/stop":
                    ui.stop()
                elif path == "/api/reset":
                    if ui.phase not in ("installing", "running"):
                        ui.phase, ui.message, ui.folder = "setup", "", None
                else:
                    return self._json({"error": "not found"}, 404)
            except (RuntimeError, ConfigError, AdbError) as e:
                return self._json({"error": str(e)}, 400)
            self._json({"ok": True})
    return H


def serve(out: Path = Path("qa-runs"), port: int = PORT, camera_url: Optional[str] = None,
          adb_path: Optional[str] = None, open_browser: bool = True) -> None:
    ui = Ui(out, camera_url, adb_path)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(ui))
    url = f"http://localhost:{port}"
    print(f"GD Metica QA: {url}  (Ctrl+C to quit)", flush=True)
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        ui.stop()
    finally:
        httpd.server_close()


def config_for(package: str) -> Config:
    f = GAMES / f"{package}.yaml"
    return Config.load(f if f.is_file() else None, None if f.is_file() else {"package": package})
