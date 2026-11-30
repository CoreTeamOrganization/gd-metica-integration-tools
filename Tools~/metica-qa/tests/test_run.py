"""Whole runs against the fake device, with fakes for the proxy, Game Probe and the traffic capture."""

import json
import threading

import pytest

from fake_device import FakeAdb, FakePlayer, FakeProxy, FakeTraffic
from metica_qa import admap
from metica_qa.runner import run
from metica_qa.steps import resolve


def _run(cfg, adb, tmp_path, *, player="fake", traffic=None, **kw):
    out = []
    if player == "fake":
        player = FakePlayer(adb)
    code, state = run(cfg, adb=adb, out=tmp_path, say=out.append, player=player, proxy=FakeProxy(adb),
                      traffic=traffic or FakeTraffic(adb), dashboard=None, **kw)
    return code, state, out


def _statuses(state):
    return {k: v["status"] for k, v in state.data["steps"].items()}


def _dump(state):
    return json.dumps(state.data["steps"], indent=1, default=str)


def test_full_run_with_game_probe(make_cfg, tmp_path):
    adb = FakeAdb()
    code, state, out = _run(make_cfg(), adb, tmp_path)
    assert _statuses(state) == {"applovin": "PASS", "admob": "PASS", "switch": "PASS", "metica": "PASS",
                                "trial": "PASS", "holdout": "PASS", "adjust": "PASS"}, _dump(state)
    assert code == 0
    folder = state.folder
    summary = (folder / "summary.md").read_text()
    assert "**Result: PASS** (7 of 7 checks passed)" in summary
    assert "| AppLovin ads | PASS |" in summary and "| Played by | Game Probe (Claude) |" in summary
    assert "## Ad map" in summary and "booster_no_coin" in summary
    assert "## Adjust revenue callbacks" in summary
    shots = [s["file"] for s in state.data["shots"]]
    assert shots[:3] == ["01_applovin_sdk.png", "02_applovin_showing.png", "03_admob.png"]
    assert any(f.endswith("_adjust_requests.png") for f in shots)
    # test IDs set in order, then reset; phone settings put back
    sets = [c[2] for c in adb.calls if c[0] == "setprop" and c[1] == "debug.metica.test_user_id"]
    assert sets[:3] == ["metica-force-test", "metica-force-holdout", ""]
    assert adb.props["debug.metica.test_user_id"] == ""
    assert adb.settings["stay_on_while_plugged_in"] == "0"
    assert adb.calls.count(("route",)) == 2 and adb.calls.count(("unroute",)) >= 2
    # the AppLovin ads check held Remote Config back, then let it through; AdMob ads blocked AppLovin
    assert (folder / "adjust_matches.json").is_file()


def test_applovin_check_and_ad_map(make_cfg, tmp_path):
    adb = FakeAdb()
    player = FakePlayer(adb)
    code, state, _ = _run(make_cfg(), adb, tmp_path, player=player, steps=["applovin", "admob", "switch", "metica"])
    assert _statuses(state)["applovin"] == "PASS", _dump(state)
    ads = {(a["type"], a["placement"]) for a in state.data["admap"]}
    assert ("interstitial", "level_end") in ads and ("rewarded", "booster_no_coin") in ads
    mem = admap.recall(adb.package)
    assert {a["k"] for a in mem} >= {"interstitial level_end", "rewarded booster_no_coin"}
    assert all(a["trigger"] == "Interstitial after Level 1 complete" for a in state.data["admap"])
    # later checks hand the ad map to Game Probe
    later = [r for r in player.runs if r[0] == "metica"]
    assert later and "placement level_end" in later[0][2]
    # Remote Config was refused at first, the game started on AppLovin, then the switch was saved
    notes = " ".join(state.data["steps"]["applovin"]["notes"])
    assert "Firebase Remote Config was refused" in notes


def test_admob_check_blocks_applovin(make_cfg, tmp_path):
    adb = FakeAdb()
    code, state, _ = _run(make_cfg(), adb, tmp_path, steps=["admob"])
    assert _statuses(state)["admob"] == "PASS", _dump(state)
    raw = next(state.folder.glob("logcat_*_admob.txt")).read_text()
    assert "BANNER IS SHOWING" not in raw and "[Admob] Appopen Showed" in raw


def test_metica_retry_rule(make_cfg, tmp_path):
    adb = FakeAdb()
    # data cleared: the first launch is on AppLovin, so the tool relaunches until Metica is main
    adb.remote_saved = False
    code, state, _ = _run(make_cfg(), adb, tmp_path, steps=["metica"])
    st = state.data["steps"]["metica"]
    assert st["status"] == "PASS", _dump(state)
    assert any(n.startswith("Attempt 1: AppLovin is main") for n in st["notes"])


def test_metica_never_main(make_cfg, tmp_path):
    adb = FakeAdb(remote_config_metica=False)
    code, state, _ = _run(make_cfg(), adb, tmp_path, steps=["switch"])
    st = state.data["steps"]["switch"]
    assert st["status"] == "FAIL" and "Metica never became main in 3 launches" in st["error"]
    assert code == 1


def test_lines_without_bracket_pref(make_cfg, tmp_path):
    adb = FakeAdb(bracket_pref=False)
    code, state, _ = _run(make_cfg(), adb, tmp_path, steps=["applovin", "admob", "switch", "metica"])
    assert set(_statuses(state).values()) == {"PASS"}, _dump(state)


def test_adjust_unmatched_and_refused(make_cfg, tmp_path):
    adb = FakeAdb()
    adb.remote_saved = True
    code, state, _ = _run(make_cfg(), adb, tmp_path, steps=["adjust"], traffic=FakeTraffic(adb, drop={"mrec"}))
    st = state.data["steps"]["adjust"]
    assert st["status"] == "FAIL"
    mrec = [c for c in st["checks"] if c["label"].startswith("MRec")][0]
    assert not mrec["ok"] and "no Adjust ad_revenue" in mrec["detail"]
    ok = [c for c in st["checks"] if c["label"].startswith("Interstitial")][0]
    assert ok["ok"] and "answer 200" in ok["detail"]
    doc = json.loads((state.folder / "adjust_matches.json").read_text())
    assert len(doc["pairs"]) == 4 and sum(p["ok"] for p in doc["pairs"]) == 3

    adb2 = FakeAdb()
    code, state2, _ = _run(make_cfg(), adb2, tmp_path / "b", steps=["adjust"], traffic=FakeTraffic(adb2, status=400))
    assert all(not c["ok"] for c in state2.data["steps"]["adjust"]["checks"] if "→ Adjust" in c["label"])


def test_no_fill_retry_with_taps(make_cfg, tmp_path):
    adb = FakeAdb(no_fill={"interstitial": 2})
    adb.remote_saved = True
    code, state, out = _run(make_cfg(), adb, tmp_path, player=None, steps=["metica"])
    assert _statuses(state)["metica"] == "PASS", _dump(state)
    assert any("attempt 1/3" in line for line in out)


def test_no_fill_gives_up(make_cfg, tmp_path):
    adb = FakeAdb(no_fill={"rewarded": 10})
    adb.remote_saved = True
    code, state, _ = _run(make_cfg(), adb, tmp_path, player=None, steps=["metica"])
    met = state.data["steps"]["metica"]
    rew = [c for c in met["checks"] if "Rewarded" in c["label"]][0]
    assert met["status"] == "FAIL" and rew["detail"] == "no rewarded ad after 3 attempt(s) of 1 s each"


def test_resume_skips_passed_checks(make_cfg, tmp_path):
    adb = FakeAdb()
    _, first, _ = _run(make_cfg(), adb, tmp_path, steps=["applovin", "admob"])
    code, state, out = _run(make_cfg(), adb, tmp_path, steps=["applovin", "admob", "switch"], resume=True)
    assert state.folder == first.folder
    assert any("AppLovin ads: passed before, skipped" in line for line in out)
    assert _statuses(state)["switch"] == "PASS"


def test_interrupt_still_resets_device(make_cfg, tmp_path):
    adb = FakeAdb()
    adb.remote_saved = True

    class Boom(FakePlayer):
        def start(self, *a, **kw):
            if adb.props.get("debug.metica.test_user_id") == "metica-force-test":
                raise KeyboardInterrupt
            super().start(*a, **kw)
    code, state, out = _run(make_cfg(), adb, tmp_path, player=Boom(adb), steps=["trial"])
    assert code == 130
    assert adb.props["debug.metica.test_user_id"] == ""
    assert adb.settings["stay_on_while_plugged_in"] == "0"
    assert "**Result: INTERRUPTED**" in (state.folder / "summary.md").read_text()


def test_metica_on_question(make_cfg, tmp_path):
    asked = []
    _run(make_cfg(), FakeAdb(), tmp_path, steps=["admob"], confirm=asked.append)
    assert asked and "Turn Metica on in Firebase Remote Config" in asked[0]


def test_game_probe_accepts_privacy_after_pm_clear(make_cfg, tmp_path):
    # the GD SDK (and its Remote Config fetch) waits for the privacy panel; Remote Config stays blocked until the
    # main network is chosen, however long that takes
    adb = FakeAdb(privacy=True)
    player = FakePlayer(adb)
    code, state, out = _run(make_cfg(), adb, tmp_path, player=player, steps=["applovin", "admob", "switch"])
    assert _statuses(state) == {"applovin": "PASS", "admob": "PASS", "switch": "PASS"}, _dump(state)
    assert adb.privacy_accepts == 2          # applovin + admob both clear data
    assert [k for k, *_ in player.runs if k.startswith("privacy_")] == ["privacy_applovin", "privacy_admob"]
    assert any("privacy policy accepted (Game Probe)" in line for line in out)


def test_a_launch_hung_on_the_privacy_panel_is_cleared_and_relaunched(make_cfg, tmp_path):
    adb = FakeAdb(privacy=True)
    adb.privacy_hangs = 1
    player = FakePlayer(adb)
    code, state, out = _run(make_cfg(), adb, tmp_path, player=player, steps=["admob"])
    assert _statuses(state)["admob"] == "PASS", _dump(state)
    assert adb.calls.count(("launch_clean",)) == 2 and adb.privacy_accepts == 1
    assert any("did not get past its privacy panel: pm clear and launch again (2 of 2)" in line for line in out)


def test_switch_uses_the_games_fetch_line_when_the_sdk_has_no_saved_line(make_cfg, tmp_path, monkeypatch):
    from metica_qa.steps.base import Context
    monkeypatch.setattr(Context, "build_logs", lambda self, key: False if key == "remote_saved" else None)
    adb = FakeAdb()
    adb.remote_saved = True

    def fetch():
        if adb.pid:
            adb.line("Unity", "[GARemoteConfigBridge] Raw JSON from Firebase: '{\"ShowAds\":true}'")
            adb.line("Monetization", "[Firebase] 1st RemoteValue of key 'UseMetica' is 'True' with source 'RemoteValue'")
            adb.remote_saved = True
    adb.fetch_remote = fetch
    cfg = make_cfg(remote_fetch_line={"text": "Raw JSON", "regex": r"\[GARemoteConfigBridge\] Raw JSON from Firebase:",
                                      "tag": "Unity", "search": "Raw JSON from Firebase"})
    code, state, _ = _run(cfg, adb, tmp_path, steps=["switch"])
    step = state.data["steps"]["switch"]
    assert step["status"] == "PASS", _dump(state)
    labels = [c["label"] for c in step["checks"]]
    assert "Raw JSON" in labels and any("UseMetica" in lb for lb in labels)


def test_networks_limit_what_each_check_tests(make_cfg, tmp_path):
    # a game without rewarded ads: no network is asked for one; Metica follows AppLovin
    nets = {"admob": ["interstitial", "banner", "mrec", "app_open"],
            "applovin": ["interstitial", "banner", "mrec", "app_open"], "metica": ["banner"]}
    adb = FakeAdb()
    player = FakePlayer(adb)
    code, state, _ = _run(make_cfg(networks=nets, metica_follows_applovin=True), adb, tmp_path, player=player,
                          steps=["applovin", "admob", "switch", "metica", "trial"])
    assert _statuses(state)["metica"] == "PASS", _dump(state)
    asked = [fmt for _, goals, _ in player.runs for fmt, _ in goals]
    assert "rewarded" not in asked and "interstitial" in asked
    metica = state.data["steps"]["metica"]
    assert not any("Rewarded" in c["label"] for c in metica["checks"])
    assert any("rewarded" in n for n in metica["notes"])           # follows AppLovin: banner list ignored
    trial = state.data["steps"]["trial"]
    assert [c["label"] for c in trial["checks"] if "revenue" in c["label"]] == ["5 × [Metica] Interstitial revenue paid"]


def test_networks_config_rules(make_cfg, tmp_path):
    from metica_qa.config import ConfigError, parse_networks, save_networks
    cfg = make_cfg(networks={"metica": ["banner"]}, metica_follows_applovin=False)
    assert cfg.formats_for("metica") == ["banner"]
    assert cfg.formats_for("admob") == ["interstitial", "banner", "mrec", "rewarded", "app_open"]
    with pytest.raises(ConfigError, match="does not serve app open"):
        make_cfg(networks={"metica": ["app_open"]}, metica_follows_applovin=False)
    doc = parse_networks({"networks": {"admob": ["banner"], "applovin": ["app_open", "banner"], "metica": []},
                          "metica_follows_applovin": True})
    assert doc["networks"]["metica"] == ["banner"] and doc["networks"]["applovin"] == ["banner", "app_open"]
    # saving keeps the YAML's comments and other keys
    f = tmp_path / "g.yaml"
    f.write_text("# my game\npackage: com.x.y\nname: X  # shown name\n", encoding="utf-8")
    save_networks(f, "com.x.y", doc)
    text = f.read_text(encoding="utf-8")
    assert "# my game" in text and "# shown name" in text and "metica_follows_applovin: true" in text
    from metica_qa.config import Config
    assert Config.load(f).formats_for("applovin") == ["banner", "app_open"]


def test_ctrl_c_at_metica_on_question_stops_cleanly(make_cfg, tmp_path):
    def stop(_text):
        raise KeyboardInterrupt
    code, _, out = _run(make_cfg(), FakeAdb(), tmp_path, steps=["admob"], confirm=stop)
    assert code == 130
    assert any("Stopped before any check ran" in line for line in out)


def test_qa_hook_driver(make_cfg, tmp_path):
    adb = FakeAdb(hook=True)
    adb.remote_saved = True
    code, state, _ = _run(make_cfg(driver="hook", taps={}), adb, tmp_path, player=None, steps=["metica"])
    assert _statuses(state)["metica"] == "PASS", _dump(state)
    cmds = [c[1] for c in adb.calls if c[0] == "broadcast"]
    assert "show_interstitial" in cmds


def test_manual_driver(make_cfg, tmp_path):
    adb = FakeAdb()
    adb.remote_saved = True
    out = []

    def tester(msg):
        out.append(msg)
        for fmt in ("interstitial", "rewarded", "MREC"):
            if f"show one {fmt} ad" in msg:
                threading.Timer(0.05, adb.show, [fmt.lower()]).start()
        if ">> Close" in msg:
            threading.Timer(0.05, adb.back).start()

    code, state = run(make_cfg(driver="manual", taps={}), adb=adb, out=tmp_path, say=tester, player=None,
                      proxy=FakeProxy(adb), traffic=FakeTraffic(adb), dashboard=None, steps=["metica"])
    assert _statuses(state)["metica"] == "PASS", _dump(state)


def test_resolve_steps():
    assert resolve(["admob", "applovin"]) == ["applovin", "admob"]
    assert resolve(None)[0] == "applovin" and resolve(None)[-1] == "adjust"
    with pytest.raises(ValueError):
        resolve(["fresh"])


def test_run_refuses_play_split_base(make_cfg, tmp_path, monkeypatch):
    from metica_qa import apkinfo
    from metica_qa.runner import RunError
    apk = tmp_path / "base.apk"
    apk.write_bytes(b"PK")
    monkeypatch.setattr(apkinfo, "scan", lambda p: {"package": "com.kkz.animal.skincare.games", "split_base": True,
                                                     "pairip": True, "literals": None})
    adb = FakeAdb()
    with pytest.raises(RunError, match="base part of a Google Play install"):
        _run(make_cfg(apk=str(apk)), adb, tmp_path / "out")
    assert not [c for c in adb.calls if c[0] == "install"]


def test_switch_adapts_to_build_without_saved_line(make_cfg, tmp_path, monkeypatch):
    from metica_qa import apkinfo
    apk = tmp_path / "ci.apk"
    apk.write_bytes(b"PK")
    lits = {k: True for k in apkinfo.LITERALS}
    lits["remote_saved"] = False
    monkeypatch.setattr(apkinfo, "scan", lambda p: {"package": "com.kkz.animal.skincare.games", "split_base": False,
                                                     "pairip": False, "gdsdk": "5.4.0", "literals": lits})
    adb = FakeAdb()
    adb.remote_saved = True
    code, state, out = _run(make_cfg(apk=str(apk)), adb, tmp_path / "out", steps=["switch", "adjust"])
    sw = state.data["steps"]["switch"]
    assert sw["status"] == "PASS", _dump(state)
    assert any("never logs 'Remote Switch saved'" in n for n in sw["notes"])
    assert ("install", str(apk)) in adb.calls


def test_ad_map_from_metica_when_build_has_no_max_revenue_lines(make_cfg, tmp_path):
    adb = FakeAdb(max_revenue_logs=False)
    player = FakePlayer(adb)
    code, state, _ = _run(make_cfg(), adb, tmp_path, player=player, steps=["applovin", "admob", "switch", "metica", "trial"])
    assert any("Ad map: no AppLovin revenue line" in n for n in state.data["steps"]["applovin"]["notes"])
    assert any("from Metica's revenue lines" in n for n in state.data["steps"]["metica"]["notes"])
    trial = [r for r in player.runs if r[0] == "trial"][0]
    assert "placement booster_no_coin" in trial[2]
