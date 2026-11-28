"""Whole runs against the fake device."""

import json
import threading

import pytest

from fake_device import FakeAdb
from metica_qa.runner import run
from metica_qa.steps import resolve


def _run(cfg, adb, tmp_path, **kw):
    out = []
    code, state = run(cfg, adb=adb, out=tmp_path, say=out.append, **kw)
    return code, state, out


def _statuses(state):
    return {k: v["status"] for k, v in state.data["steps"].items()}


def test_full_run_with_taps(make_cfg, tmp_path):
    adb = FakeAdb()
    code, state, out = _run(make_cfg(), adb, tmp_path)
    assert _statuses(state) == {"fresh": "PASS", "admob": "PASS", "applovin": "PASS", "remote": "PASS",
                                "metica": "PASS", "5x5": "PASS", "adjust": "SKIP"}, \
        json.dumps(state.data["steps"], indent=1)
    assert code == 0
    folder = state.folder
    assert folder.parent.name == "1.0.3" and folder.parent.parent.name == adb.package
    summary = (folder / "summary.md").read_text()
    assert "**Result: PASS**" in summary
    assert "| GDMonetization | 6.2.1 |" in summary and "| Metica SDK | 2.45.6 |" in summary
    assert "SM-A515F" in summary and "13 (API 33)" in summary
    assert "MISSING ADAPTERS" in summary
    shots = [s["file"] for s in state.data["shots"]]
    assert shots[:4] == ["01_admob.png", "02_applovin.png", "03_remote_switch_session1.png",
                         "04_remote_switch_session2.png"]
    assert "07_5x5_trial_revenue.png" in shots and "10_5x5_holdout_dashboard.png" in shots
    # raw files hold every line, other apps included
    first = (folder / "logcat_01_fresh.txt").read_text()
    assert "  9999 " in first and "[SDK] Session Count : 1" in first
    # test user ids set in order, then reset
    sets = [c[2] for c in adb.calls if c[0] == "setprop" and c[1] == "debug.metica.test_user_id"]
    assert sets[:3] == ["metica-force-test", "metica-force-holdout", ""]
    assert adb.props["debug.metica.test_user_id"] == ""
    assert adb.props["debug.gdsdk.qa"] == ""
    # 5x5: five of each, per group
    five = state.data["steps"]["5x5"]["checks"]
    counts = [c for c in five if "revenue paid" in c["label"]]
    assert len(counts) == 4 and all(len(c["refs"]) >= 5 for c in counts)
    assert ("launch_clean",) in adb.calls
    assert "taps" in state.data["meta"]["driver_used"]


def test_no_fill_is_retried(make_cfg, tmp_path):
    adb = FakeAdb(no_fill={"interstitial": 2})
    code, state, out = _run(make_cfg(), adb, tmp_path, steps=["remote", "metica"])
    assert _statuses(state)["metica"] == "PASS"
    assert any("attempt 1/3" in line for line in out)


def test_no_fill_gives_up(make_cfg, tmp_path):
    adb = FakeAdb(no_fill={"rewarded": 10})
    code, state, _ = _run(make_cfg(), adb, tmp_path, steps=["remote", "metica"])
    met = state.data["steps"]["metica"]
    assert met["status"] == "FAIL" and code == 1
    rew = [c for c in met["checks"] if "Rewarded" in c["label"]][0]
    assert rew["detail"] == "no rewarded ad after 3 attempt(s) of 1 s each"


def test_remote_switch_missing(make_cfg, tmp_path):
    adb = FakeAdb(remote_config_metica=False)
    code, state, _ = _run(make_cfg(), adb, tmp_path, steps=["remote", "metica"])
    st = state.data["steps"]
    assert st["remote"]["status"] == "FAIL"
    assert "not seen within" in st["remote"]["checks"][0]["detail"]
    assert st["metica"]["status"] == "FAIL" and "run the remote step first" in st["metica"]["error"]
    assert code == 1


def test_resume_skips_passed_steps(make_cfg, tmp_path):
    adb = FakeAdb()
    _, first, _ = _run(make_cfg(), adb, tmp_path, steps=["admob"])
    assert set(first.data["steps"]) == {"fresh", "admob"}
    code, state, out = _run(make_cfg(), adb, tmp_path, steps=["admob", "remote", "metica"], resume=True)
    assert state.folder == first.folder
    assert any("Fresh start: passed before, skipped" in line for line in out)
    assert _statuses(state)["remote"] == "PASS" and _statuses(state)["metica"] == "PASS"
    files = [s["file"] for s in state.data["sessions"]]
    assert files[0] == "logcat_01_fresh.txt" and len(files) == len(set(files))


def test_interrupt_still_resets_device(make_cfg, tmp_path):
    adb = FakeAdb()

    def boom(x, y):
        if adb.props.get("debug.metica.test_user_id") == "metica-force-test":
            raise KeyboardInterrupt
    adb.on_tap = boom
    code, state, out = _run(make_cfg(), adb, tmp_path, steps=["remote", "5x5"])
    assert code == 130
    assert adb.props["debug.metica.test_user_id"] == ""
    assert adb.props["debug.gdsdk.qa"] == ""
    assert "**Result: INTERRUPTED**" in (state.folder / "summary.md").read_text()


def test_qa_hook_driver(make_cfg, tmp_path):
    adb = FakeAdb(hook=True)
    code, state, _ = _run(make_cfg(driver="hook", taps={}), adb, tmp_path, steps=["remote", "metica"])
    assert _statuses(state)["metica"] == "PASS", json.dumps(state.data["steps"]["metica"], indent=1)
    cmds = [c[1] for c in adb.calls if c[0] == "broadcast"]
    assert "show_interstitial" in cmds and "ready_for_next_interstitial" in cmds
    assert state.data["meta"]["driver_used"] == ["hook"]


def test_hook_required_but_missing(make_cfg, tmp_path):
    adb = FakeAdb(hook=False)
    code, state, _ = _run(make_cfg(driver="hook", taps={}), adb, tmp_path, steps=["remote", "metica"])
    assert "Hook ready" in state.data["steps"]["metica"]["error"]


def test_manual_driver(make_cfg, tmp_path):
    adb = FakeAdb()
    out = []

    def tester(msg):
        out.append(msg)
        # the "tester" reacts to the prompts like a person would
        for fmt in ("interstitial", "rewarded", "MREC"):
            if f"show one {fmt} ad" in msg:
                threading.Timer(0.05, adb.show, [fmt.lower()]).start()
        if ">> Close" in msg:
            threading.Timer(0.05, adb.back).start()

    code, state = run(make_cfg(driver="manual", taps={}), adb=adb, out=tmp_path, say=tester,
                      steps=["remote", "metica"])
    assert _statuses(state)["metica"] == "PASS", json.dumps(state.data["steps"]["metica"], indent=1)
    assert any("Please show one interstitial ad" in m for m in out)


def test_resolve_steps():
    assert resolve(["remote", "admob"]) == ["fresh", "admob", "remote"]
    assert resolve(["metica"]) == ["metica"]
    assert resolve(None)[0] == "fresh"
    with pytest.raises(ValueError):
        resolve(["nope"])
