"""Client for the Logcat Camera: the Unity Editor script in unity-logcat-camera/ that drives
Unity's own Android Logcat window and reads its pixels off the screen.

    cam = Camera()                        # http://127.0.0.1:8686
    info = cam.probe()                    # package version, editor pid, Unity's adb path
    cam.set_device("R58M12ABC")
    cam.select_process(package, pid)      # again after every launch: the pid changes
    cam.set_filter("as main")
    cam.highlight([row_of(line)])         # select the proof rows and scroll them into view
    cam.capture("/abs/path/03_remote_switch_session1.png")

Every failure raises CameraError with the camera's own reason. Nothing is drawn or faked here.
"""

from __future__ import annotations

import json
import platform
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

DEFAULT_URL = "http://127.0.0.1:8686"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class CameraError(RuntimeError):
    pass


def _foreground_exe() -> str:
    """File name of the process that owns the foreground window, on Windows ('' when unknown)."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32  # type: ignore[attr-defined]
    k = ctypes.windll.kernel32  # type: ignore[attr-defined]
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    k.OpenProcess.restype = wintypes.HANDLE
    p = wintypes.DWORD(0)
    u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(p))
    h = k.OpenProcess(0x1000, False, p.value)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return ""
        return buf.value.rsplit("\\", 1)[-1]
    finally:
        k.CloseHandle(h)


def _raise_windows(pid: int) -> bool:
    """Put the main window of process `pid` in front, on Windows. True when it is in front.

    SetForegroundWindow alone is refused for a background process (the window only flashes in the task bar).
    Attaching to the input of the thread that owns the foreground lifts that; a tap of Alt is the fallback.
    """
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32  # type: ignore[attr-defined]
    k = ctypes.windll.kernel32  # type: ignore[attr-defined]
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD

    def owner(hwnd) -> int:
        p = wintypes.DWORD(0)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        return p.value

    found: list = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        # the editor's main window: visible, top level, no owner, with a title
        if (owner(hwnd) == pid and u.IsWindowVisible(hwnd) and not u.GetWindow(hwnd, 4)
                and u.GetWindowTextLengthW(hwnd) > 0):
            found.append(hwnd)
            return False
        return True

    u.EnumWindows(each, 0)
    if not found:
        return False
    hwnd = found[0]
    if owner(u.GetForegroundWindow()) == pid:
        return True
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)  # SW_RESTORE
    fg_thread = u.GetWindowThreadProcessId(u.GetForegroundWindow(), None)
    me = k.GetCurrentThreadId()
    attached = bool(fg_thread and fg_thread != me and u.AttachThreadInput(me, fg_thread, True))
    try:
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
    finally:
        if attached:
            u.AttachThreadInput(me, fg_thread, False)
    if owner(u.GetForegroundWindow()) != pid:
        u.keybd_event(0x12, 0, 0, 0)       # Alt down: Windows then allows a foreground change
        u.SetForegroundWindow(hwnd)
        u.keybd_event(0x12, 0, 2, 0)       # Alt up
    return owner(u.GetForegroundWindow()) == pid


def row_of(line) -> dict:
    """A logcat.LogLine as the camera matches it against the window's rows."""
    return {"time": f"{line.date} {line.time}", "pid": int(line.pid), "tid": int(line.tid), "tag": line.tag,
            "message": line.msg}


class Camera:
    def __init__(self, url: str = DEFAULT_URL, timeout: float = 200.0):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.info: dict = {}
        # the camera is on loopback: never send its calls through an HTTP(S)_PROXY
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def call(self, command: str, **body) -> dict:
        data = json.dumps({k: v for k, v in body.items() if v is not None}).encode("utf-8")
        req = urllib.request.Request(f"{self.url}/{command}", data=data, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with self._open(req, timeout=self.timeout) as resp:
                doc = json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                doc = json.loads(e.read().decode("utf-8") or "{}")
            except (ValueError, OSError):
                doc = {}
            raise CameraError(f"Logcat Camera {command}: {doc.get('error') or f'HTTP {e.code}'}") from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            reason = getattr(e, "reason", e)
            raise CameraError(
                f"Logcat Camera not reachable at {self.url} ({reason}). Open the unity-logcat-camera project in Unity "
                "(the Console says '[LogcatCamera] Listening on …'), or pass --no-camera for a run without "
                "screenshots.") from None
        if not doc.get("ok", False):
            raise CameraError(f"Logcat Camera {command}: {doc.get('error') or 'failed'}")
        return doc

    # -- commands --
    def probe(self) -> dict:
        self.info = self.call("probe")
        return self.info

    def show(self) -> dict:
        return self.call("show")

    def set_device(self, serial: str) -> dict:
        return self.call("setDevice", deviceId=serial)

    def select_process(self, package: str, pid: int, timeout: float = 10) -> dict:
        res = self.call("selectProcess", package=package, pid=int(pid), timeoutSeconds=timeout)
        if int(res.get("processId", 0)) != int(pid):
            raise CameraError(f"Logcat Camera selected process {res.get('processId')}, not {pid}")
        return res

    def set_filter(self, text: str) -> dict:
        res = self.call("setFilter", filter=text)
        if res.get("filter") != text:
            raise CameraError(f"Logcat window search shows {res.get('filter')!r}, not {text!r}")
        return res

    def highlight(self, rows: list[dict], timeout: float = 20) -> dict:
        res = self.call("highlight", rows=rows, timeoutSeconds=timeout)
        idx = res.get("indices") or []
        if len(idx) != len(rows) or any(i < 0 for i in idx):
            raise CameraError(f"Logcat Camera found rows {idx} for {len(rows)} proof line(s)")
        return res

    def capture(self, path: Path) -> dict:
        path = Path(path).resolve()
        self.bring_unity_to_front()
        res = self.call("capture", path=str(path))
        data = path.read_bytes() if path.is_file() else b""
        if not data.startswith(PNG_MAGIC):
            raise CameraError(f"Logcat Camera said it wrote {path}, but there is no PNG there")
        return res

    # -- the window must be on top: ReadScreenPixel reads whatever is on screen --
    def bring_unity_to_front(self) -> None:
        pid = int(self.info.get("editorPid") or 0)
        if not pid:
            return
        system = platform.system()
        if system == "Windows":
            # The tool usually runs in a terminal that is not in front, and Windows only lets the foreground
            # process hand the foreground over, so raise Unity's window from here; the camera then checks it.
            try:
                front = _raise_windows(pid)
                locked = not front and _foreground_exe().lower() == "lockapp.exe"
            except (OSError, AttributeError):
                locked = False
            if locked:
                raise CameraError("This computer is locked (the Windows lock screen is in front), so Unity's window "
                                  "cannot be shown or read. Unlock it and keep it unlocked during the run.")
        elif system == "Darwin":
            script = f'tell application "System Events" to set frontmost of (first process whose unix id is {pid}) to true'
            subprocess.run(["osascript", "-e", script], capture_output=True, timeout=15)
            check = 'tell application "System Events" to get unix id of first process whose frontmost is true'
            out = subprocess.run(["osascript", "-e", check], capture_output=True, text=True, timeout=15)
            front = (out.stdout or "").strip()
            if front != str(pid):
                raise CameraError(
                    "Could not bring Unity to the front (macOS needs Automation permission for your terminal to "
                    f"control System Events). Front process: {front or 'unknown'}, Unity: {pid}.")


def check_ready(info: dict, verified: Optional[str] = None) -> None:
    """Probe answer → nothing, or CameraError naming what is wrong."""
    if info.get("missing"):
        raise CameraError("Logcat Camera: Android Logcat lacks " + ", ".join(info["missing"]))
    want = verified or info.get("verifiedVersion")
    if want and info.get("packageVersion") not in [v.strip() for v in str(want).split(",")]:
        raise CameraError(f"Logcat Camera: Android Logcat is {info.get('packageVersion')}, verified only for {want}")
