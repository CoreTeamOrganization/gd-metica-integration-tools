"""Thin adb wrapper for one device and one package.

Process ids, relaunch, clean relaunch and crash checks come from
gd-ad-sdk-validator's devicelog (see validator_lib). Everything else is a
plain adb call.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from metica_qa import validator_lib


class AdbError(RuntimeError):
    pass


def find_adb(explicit: Optional[str] = None) -> str:
    cands = []
    if explicit:
        cands.append(Path(explicit).expanduser())
    if os.environ.get("ADB"):
        cands.append(Path(os.environ["ADB"]).expanduser())
    which = shutil.which("adb")
    if which:
        cands.append(Path(which))
    name = "adb.exe" if os.name == "nt" else "adb"
    for env in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(env):
            cands.append(Path(os.environ[env]) / "platform-tools" / name)
    cands += [Path.home() / "Library/Android/sdk/platform-tools" / name,
              Path.home() / "Android/Sdk/platform-tools" / name,
              Path(os.environ.get("LOCALAPPDATA", "")) / "Android/Sdk/platform-tools" / name]
    for c in cands:
        if c.is_file():
            return str(c)
    raise AdbError("adb not found. Install Android platform-tools, put adb on PATH, or set ADB=/path/to/adb.")


def list_devices(adb: str) -> list[tuple[str, str]]:
    """(serial, state) for every attached device, e.g. ("R58M…", "device")."""
    try:
        out = subprocess.run([adb, "devices"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError) as e:
        raise AdbError(f"adb devices failed: {e}") from e
    found = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            found.append((parts[0], parts[1]))
    return found


_RESUMED = re.compile(r"(?:mResumedActivity|topResumedActivity|ResumedActivity)\s*[:=]\s*"
                      r"ActivityRecord\{\S+\s+u\d+\s+(\S+?/\S+?)[\s}]")
_VERSION_NAME = re.compile(r"versionName=(\S+)")
_VERSION_CODE = re.compile(r"versionCode=(\d+)")


def normalize_component(component: str) -> str:
    """'com.game/.Main' → 'com.game/com.game.Main'."""
    if "/" not in component:
        return component
    pkg, cls = component.split("/", 1)
    return f"{pkg}/{pkg}{cls}" if cls.startswith(".") else component


class Adb:
    def __init__(self, path: str, serial: Optional[str], package: str, validator_path: Optional[str] = None):
        self.path = path
        self.serial = serial
        self.package = package
        self._validator_path = validator_path
        self._launcher: Optional[str] = None

    @property
    def dl(self):
        return validator_lib.devicelog(self._validator_path)

    def _cmd(self, *args: str) -> list[str]:
        return [self.path, *(["-s", self.serial] if self.serial else []), *args]

    def run(self, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(self._cmd(*args), capture_output=True, text=True, errors="replace",
                                  timeout=timeout)
        except FileNotFoundError as e:
            raise AdbError(f"adb not found at {self.path}") from e
        except subprocess.TimeoutExpired as e:
            raise AdbError(f"adb {' '.join(args[:3])} … timed out after {timeout:.0f} s") from e

    def shell(self, *args: str, timeout: float = 60) -> str:
        return (self.run("shell", *args, timeout=timeout).stdout or "").strip()

    # -- device --
    def ensure_connected(self) -> None:
        r = self.run("get-state", timeout=15)
        state = (r.stdout or "").strip()
        if state != "device":
            msg = (r.stderr or r.stdout or "").strip() or state or "no answer"
            raise AdbError(f"Device {self.serial or '(default)'} is not ready: {msg}")

    def getprop(self, name: str) -> str:
        return self.shell("getprop", name)

    def setprop(self, name: str, value: str) -> None:
        # adb shell joins its arguments into one sh command line, so quote the value
        r = self.run("shell", "setprop", name, shlex.quote(value), timeout=20)
        if r.returncode != 0:
            raise AdbError(f"setprop {name} failed: {(r.stderr or r.stdout).strip()}")

    def device_info(self) -> dict:
        p = self.getprop
        return {
            "serial": self.serial or "",
            "manufacturer": p("ro.product.manufacturer"),
            "model": p("ro.product.model"),
            "android": p("ro.build.version.release"),
            "sdk": p("ro.build.version.sdk"),
            "tz_offset": self.shell("date", "+%z"),   # logcat threadtime is device-local
            "timezone": p("persist.sys.timezone"),
        }

    # -- app --
    def is_installed(self) -> bool:
        return f"package:{self.package}" in self.shell("pm", "list", "packages", self.package).split()

    def install(self, apk: str) -> None:
        r = self.run("install", "-r", str(apk), timeout=900)
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        if "Success" not in out:
            hint = ""
            if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in out:
                hint = f"\nThe installed app has another signature. Uninstall it first: adb uninstall {self.package}"
            elif "INSTALL_FAILED_VERSION_DOWNGRADE" in out:
                hint = f"\nThe device has a newer version. Uninstall it first: adb uninstall {self.package}"
            raise AdbError(f"Install of {apk} failed: {out[-300:]}{hint}")

    def app_version(self) -> tuple[str, str]:
        out = self.shell("dumpsys", "package", self.package)
        name = _VERSION_NAME.search(out)
        code = _VERSION_CODE.search(out)
        return (name.group(1) if name else ""), (code.group(1) if code else "")

    def force_stop(self) -> None:
        self.shell("am", "force-stop", self.package, timeout=20)

    def launch(self) -> None:
        err = self.dl.relaunch(self.path, self.serial, self.package)
        if err:
            raise AdbError(f"Launch of {self.package} failed: {err}")

    def launch_clean(self) -> None:
        err = self.dl.relaunch_clean(self.path, self.serial, self.package)
        if err:
            raise AdbError(f"pm clear + launch of {self.package} failed: {err}")

    def bring_to_front(self) -> None:
        """Launcher intent without force-stop: an app in the background comes back."""
        self.shell("monkey", "-p", self.package, "-c", "android.intent.category.LAUNCHER", "1", timeout=30)

    def app_pids(self) -> set:
        return self.dl.app_pids(self.path, self.serial, self.package)

    def main_pid(self) -> str:
        """The app's main process id ("" when not running); not its ":service" processes."""
        out = self.shell("pidof", self.package, timeout=15).split()
        if out and out[0].isdigit():
            return out[0]
        # devices without pidof
        for line in self.shell("ps", "-A", "-o", "PID,NAME", timeout=15).splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1] == self.package:
                return parts[0]
        return ""

    def logcat_buffer(self, size: str = "16M") -> bool:
        """Grow the device log buffer, so a session's first lines are still there when the Logcat
        window reads them. Lasts until the device reboots."""
        try:
            return self.run("logcat", "-G", size, timeout=20).returncode == 0
        except AdbError:
            return False

    def crashed(self) -> bool:
        return self.dl.crashed(self.path, self.serial, self.package)

    def clock_offset(self) -> float:
        """This computer's clock minus the phone's, in seconds."""
        return float(self.dl.measure_clock_offset(self.path, self.serial))

    def stay_on(self) -> str:
        """Keep the screen on while plugged in (Game Probe needs it). Returns the old value, to put back."""
        old = self.shell("settings", "get", "global", "stay_on_while_plugged_in")
        self.shell("settings", "put", "global", "stay_on_while_plugged_in", "7")
        return old

    def restore_stay_on(self, old: str) -> None:
        self.shell("settings", "put", "global", "stay_on_while_plugged_in", old if (old or "").isdigit() else "0")

    def resumed_activity(self) -> str:
        out = self.shell("dumpsys", "activity", "activities", timeout=20)
        m = _RESUMED.search(out)
        return normalize_component(m.group(1)) if m else ""

    def launcher_activity(self) -> str:
        if self._launcher is None:
            out = self.shell("cmd", "package", "resolve-activity", "--brief",
                             "-c", "android.intent.category.LAUNCHER", self.package)
            comp = next((ln.strip() for ln in reversed(out.splitlines()) if "/" in ln), "")
            self._launcher = normalize_component(comp)
        return self._launcher

    # -- input --
    def key(self, code: int) -> None:
        self.shell("input", "keyevent", str(code))

    def home(self) -> None:
        self.key(3)

    def back(self) -> None:
        self.key(4)

    def tap(self, x: float, y: float) -> None:
        self.shell("input", "tap", str(int(x)), str(int(y)))

    def broadcast(self, action: str, extras: dict) -> str:
        args = ["am", "broadcast", "-a", action, "-p", self.package]
        for k, v in extras.items():
            args += ["--es", k, shlex.quote(str(v))]
        return self.shell(*args, timeout=20)

    # -- log --
    def logcat_clear(self) -> None:
        # some devices refuse to clear one of the buffers; the stream still works
        try:
            self.run("logcat", "-c", timeout=20)
        except AdbError:
            pass

    def logcat_stream(self) -> subprocess.Popen:
        """Raw `adb logcat -v threadtime`, every line, as the device prints it."""
        try:
            return subprocess.Popen(self._cmd("logcat", "-v", "threadtime"), stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, errors="replace", bufsize=1,
                                    start_new_session=True)
        except OSError as e:
            raise AdbError(f"adb logcat failed to start: {e}") from e
