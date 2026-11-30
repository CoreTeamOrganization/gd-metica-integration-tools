"""Screenshots through the Logcat Camera: the runner side, and the HTTP client."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from fake_device import FakeAdb, FakeCamera, FakePlayer, FakeProxy, FakeTraffic
from metica_qa.camera_client import PNG_MAGIC, Camera, CameraError, check_ready, row_of
from metica_qa.config import Config
from metica_qa.logcat import parse_line
from metica_qa.runner import RunError, adb_path, run


def _run(cfg, adb, cam, tmp_path, **kw):
    out = []
    code, state = run(cfg, adb=adb, camera=cam, out=tmp_path, say=out.append, player=FakePlayer(adb),
                      proxy=FakeProxy(adb), traffic=FakeTraffic(adb), dashboard=None, **kw)
    return code, state, out


def test_every_screenshot_taken_with_search_and_proof(make_cfg, tmp_path):
    adb = FakeAdb()
    cam = FakeCamera(adb)
    code, state, _ = _run(make_cfg(), adb, cam, tmp_path, steps=["applovin", "admob", "switch", "metica", "trial", "holdout"])
    assert code == 0, json.dumps(state.data["steps"], indent=1)
    shots = {s["file"]: s for s in state.data["shots"]}
    logcat_shots = [s for s in state.data["shots"] if s["kind"] == "logcat"]
    assert all(s["status"] == "ok" for s in logcat_shots), [s["status"] for s in logcat_shots]
    for s in logcat_shots:
        assert (state.folder / s["file"]).read_bytes().startswith(PNG_MAGIC)
    assert shots["03_admob.png"]["filter"] == "[admob]"
    assert shots["05_metica_as_main.png"]["filter"] == "as main"
    # the window was pointed at every new process, and set up once
    selects = [c for c in cam.calls if c[0] == "selectProcess"]
    sessions = [s for s in state.data["sessions"]]
    assert [str(c[2]) for c in selects] == [s["camera_pid"] for s in sessions]
    assert cam.calls[:3] == [("probe",), ("show",), ("setDevice", "FAKE01")]
    assert ("logcat_buffer", "16M") in adb.calls
    # search, then select the proof, then capture
    i = cam.calls.index(("capture", "05_metica_as_main.png"))
    assert cam.calls[i - 2] == ("setFilter", "as main")
    assert cam.calls[i - 1] == ("highlight", ["[SDK] Using Metica as main AdNetwork (Metica)"])
    five = [c for c in cam.calls if c[0] == "highlight" and len(c[1]) == 10]
    assert len(five) == 2       # 5 interstitial + 5 rewarded lines, Trial and Holdout
    assert all(c["ok"] for c in state.data["steps"]["switch"]["checks"])
    summary = (state.folder / "summary.md").read_text()
    assert "| Logcat Camera | Android Logcat 1.4.7 in Unity 2022.3.40f1 (WindowsEditor) |" in summary
    assert "| 03_admob.png | admob | `[admob]` | ok |" in summary


def test_failed_screenshot_fails_the_step_and_run_goes_on(make_cfg, tmp_path):
    adb = FakeAdb()
    cam = FakeCamera(adb, fail={"highlight": "Not in the Logcat window after 20 s"})
    code, state, _ = _run(make_cfg(), adb, cam, tmp_path, steps=["applovin", "admob"])
    st = state.data["steps"]
    assert st["applovin"]["status"] == "FAIL" and st["admob"]["status"] == "PASS"
    shot = [c for c in st["applovin"]["checks"] if c["label"].startswith("Screenshot") and not c["ok"]][0]
    assert "Not in the Logcat window" in shot["detail"]
    assert state.data["shots"][0]["status"].startswith("failed: ")
    assert code == 1


def test_window_not_following_session(make_cfg, tmp_path):
    adb = FakeAdb()
    cam = FakeCamera(adb, fail={"selectProcess": "Process 1000 is 'other', not com.kkz"})
    code, state, _ = _run(make_cfg(), adb, cam, tmp_path, steps=["admob"])
    shot = [c for c in state.data["steps"]["admob"]["checks"] if c["label"].startswith("Screenshot")][0]
    assert "Process 1000 is 'other'" in shot["detail"]


def test_camera_not_ready_stops_before_the_run(make_cfg, tmp_path):
    cam = FakeCamera(fail={"probe": "Android Logcat is 1.5.0; verified only against 1.4.7"})
    with pytest.raises(RunError, match="verified only against 1.4.7"):
        run(make_cfg(), adb=FakeAdb(), camera=cam, out=tmp_path, say=lambda m: None, player=None, dashboard=None)
    assert not list(tmp_path.iterdir())


def test_no_camera_marks_screenshots_skipped(make_cfg, tmp_path):
    code, state, _ = _run(make_cfg(), FakeAdb(), None, tmp_path, steps=["admob"])
    assert state.data["shots"][0]["status"] == "skipped: --no-camera"
    assert "off (--no-camera)" in (state.folder / "summary.md").read_text()


def test_proof_must_be_visible_under_the_search(make_cfg, tmp_path, monkeypatch):
    from metica_qa import patterns as P
    monkeypatch.setitem(P.FILTERS, "admob", "nothing-matches-this")
    adb = FakeAdb()
    code, state, _ = _run(make_cfg(), adb, FakeCamera(adb), tmp_path, steps=["admob"])
    shot = [c for c in state.data["steps"]["admob"]["checks"] if c["label"].startswith("Screenshot")][0]
    assert not shot["ok"] and "does not contain 'nothing-matches-this'" in shot["detail"]


def test_unity_adb_is_used(tmp_path):
    unity = tmp_path / "adb"
    unity.write_text("")
    cfg = Config.load(None, {"package": "com.a.b"})
    said = []
    assert adb_path(cfg, str(unity), said.append) == str(unity)
    assert "Unity's adb" in said[0]


def test_row_of_matches_camera_row_format():
    ln = parse_line("11-28 14:30:00.310  4321  4350 W Monetization: [SDK] Using Metica as main AdNetwork (Metica)", 5)
    assert row_of(ln) == {"time": "11-28 14:30:00.310", "pid": 4321, "tid": 4350, "tag": "Monetization",
                          "message": "[SDK] Using Metica as main AdNetwork (Metica)"}


# -- HTTP client against a stand-in server --
class _Handler(BaseHTTPRequestHandler):
    replies: dict = {}
    seen: list = []

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        cmd = self.path.strip("/")
        self.seen.append((cmd, body))
        status, doc = self.replies.get(cmd, (200, {"ok": True}))
        if callable(doc):
            doc = doc(body)
        data = json.dumps(doc).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    _Handler.replies = {}
    _Handler.seen = []
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield httpd, _Handler
    httpd.shutdown()


def test_client_round_trip(server, tmp_path, monkeypatch):
    httpd, h = server
    # a proxy in the environment must not catch loopback calls
    monkeypatch.setenv("HTTP_PROXY", "http://10.255.255.1:3128")
    monkeypatch.setenv("http_proxy", "http://10.255.255.1:3128")
    png = tmp_path / "x.png"

    def capture(body):
        Path(body["path"]).write_bytes(PNG_MAGIC + b"data")
        return {"ok": True, "width": 10, "height": 5}

    h.replies = {
        "probe": (200, {"ok": True, "packageVersion": "1.4.7", "verifiedVersion": "1.4.7", "missing": [],
                        "editorPid": 0}),
        "selectProcess": (200, lambda b: {"ok": True, "processId": b["pid"]}),
        "setFilter": (200, lambda b: {"ok": True, "filter": b["filter"]}),
        "highlight": (200, lambda b: {"ok": True, "indices": list(range(len(b["rows"])))}),
        "capture": (200, capture),
    }
    cam = Camera(f"http://127.0.0.1:{httpd.server_port}", timeout=5)
    check_ready(cam.probe())
    cam.select_process("com.a.b", 1234)
    cam.set_filter("[admob]")
    cam.highlight([{"time": "t", "pid": 1, "tid": 1, "tag": "x", "message": "m"}])
    assert cam.capture(png)["width"] == 10
    assert [c for c, _ in h.seen] == ["probe", "selectProcess", "setFilter", "highlight", "capture"]
    assert h.seen[2][1] == {"filter": "[admob]"}
    assert h.seen[4][1]["path"] == str(png.resolve())


def test_client_errors(server, tmp_path):
    httpd, h = server
    url = f"http://127.0.0.1:{httpd.server_port}"
    h.replies = {
        "setDevice": (500, {"ok": False, "error": "Device 'X' is not in the Logcat window's device list"}),
        "setFilter": (200, {"ok": True, "filter": "old"}),
        "highlight": (200, {"ok": True, "indices": [3, -1]}),
        "capture": (200, {"ok": True}),
    }
    cam = Camera(url, timeout=5)
    with pytest.raises(CameraError, match="not in the Logcat window's device list"):
        cam.set_device("X")
    with pytest.raises(CameraError, match="search shows 'old'"):
        cam.set_filter("new")
    with pytest.raises(CameraError, match="found rows"):
        cam.highlight([{}, {}])
    with pytest.raises(CameraError, match="no PNG there"):
        cam.capture(tmp_path / "missing.png")
    with pytest.raises(CameraError, match="verified only for 1.4.7"):
        check_ready({"packageVersion": "1.5.0", "verifiedVersion": "1.4.7", "missing": []})
    httpd.shutdown()
    httpd.server_close()
    with pytest.raises(CameraError, match="not reachable"):
        Camera(url, timeout=2).probe()
