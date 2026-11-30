"""The web UI's server, against a finished fake run."""

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from fake_device import FakeAdb, FakePlayer, FakeProxy, FakeTraffic
from metica_qa.runner import run
from metica_qa.ui.server import Ui, make_handler


def _get(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_ui_serves_page_state_and_run_files(make_cfg, tmp_path):
    adb = FakeAdb()
    code, state = run(make_cfg(), adb=adb, out=tmp_path, say=lambda m: None, player=FakePlayer(adb),
                      proxy=FakeProxy(adb), traffic=FakeTraffic(adb), dashboard=None, steps=["applovin", "admob"])
    ui = Ui(tmp_path, None, None)
    ui.folder, ui.phase, ui.info = state.folder, "done", {"package": adb.package, "device": adb.serial}
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ui))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    try:
        st, body = _get(base + "/")
        assert st == 200 and b"GD Metica QA" in body
        st, body = _get(base + "/api/state")
        doc = json.loads(body)
        assert doc["phase"] == "done" and set(doc["run"]["steps"]) == {"applovin", "admob"}
        assert [c["title"] for c in doc["checks"]][:2] == ["AppLovin ads", "AdMob ads"]
        st, body = _get(base + "/files/summary.md")
        assert st == 200 and b"Metica QA" in body
        st, _ = _get(base + "/files/..%2F..%2Fsecret.txt")
        assert st == 404
        assert (state.folder / "progress.log").read_text().count("AppLovin ads") >= 1
    finally:
        httpd.shutdown()
