"""Config, adb parsing and cleanup."""

import subprocess

import pytest

from metica_qa import adb as adb_mod
from metica_qa.adb import Adb, normalize_component
from metica_qa.cleanup import Cleanup
from metica_qa.config import Config, ConfigError

DUMPSYS = """
  Display #0 (activities from top to bottom):
    mResumedActivity: ActivityRecord{e4a1b2 u0 com.kkz.animal.skincare.games/com.applovin.adview.AppLovinFullscreenActivity t123}
"""
DUMPSYS_NEW = "    topResumedActivity=ActivityRecord{9f1 u0 com.game/.MainActivity t45}\n"


def test_config_defaults_and_validation(tmp_path):
    cfg = Config.load(None, {"package": "com.kkz.animal.skincare.games"})
    assert cfg.test_user_ids == {"trial": "metica-force-test", "holdout": "metica-force-holdout"}
    assert cfg.test_user_prop == "debug.metica.test_user_id"
    assert cfg.timeout("ad") == 45 and cfg.driver == "auto"
    with pytest.raises(ConfigError):
        Config.load(None, {"package": "not a package"})
    with pytest.raises(ConfigError):
        Config.load(None, {"package": "com.a.b", "driver": "robot"})
    with pytest.raises(ConfigError):
        Config.load(None, {"package": "com.a.b", "taps": {"interstitial": [[1]]}})
    y = tmp_path / "g.yaml"
    y.write_text("package: com.a.b\napk: builds/game.apk\ntimeouts: {ad: 5}\n")
    cfg = Config.load(y)
    assert cfg.apk == str((tmp_path / "builds/game.apk").resolve())
    assert cfg.timeout("ad") == 5 and cfg.timeout("fresh") == 90


def test_shipped_game_configs_load():
    from pathlib import Path
    games = Path(__file__).resolve().parents[1] / "games"
    for y in games.glob("*.yaml"):
        Config.load(y)


def test_resumed_activity_parsing(monkeypatch):
    a = Adb("adb", "S1", "com.kkz.animal.skincare.games")
    monkeypatch.setattr(a, "shell", lambda *args, **kw: DUMPSYS)
    assert a.resumed_activity().endswith("/com.applovin.adview.AppLovinFullscreenActivity")
    monkeypatch.setattr(a, "shell", lambda *args, **kw: DUMPSYS_NEW)
    assert a.resumed_activity() == "com.game/com.game.MainActivity"
    assert normalize_component("com.g/.X") == "com.g/com.g.X"


def test_setprop_quotes_value(monkeypatch):
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(adb_mod.subprocess, "run", fake_run)
    a = Adb("adb", "S1", "com.a.b")
    a.setprop("debug.metica.test_user_id", "metica-force-holdout")
    a.setprop("debug.metica.test_user_id", "")
    assert seen[0] == ["adb", "-s", "S1", "shell", "setprop", "debug.metica.test_user_id", "metica-force-holdout"]
    assert seen[1][-1] == "''"


def test_cleanup_runs_once_in_reverse_even_when_one_fails():
    order = []
    c = Cleanup(say=lambda m: None)
    with pytest.raises(RuntimeError):
        with c:
            c.add("a", lambda: order.append("a"))
            c.add("bad", lambda: (_ for _ in ()).throw(OSError("adb gone")))
            c.add("b", lambda: order.append("b"))
            raise RuntimeError("step blew up")
    assert order == ["b", "a"]
    assert c.ran[1][0] == "bad" and "adb gone" in c.ran[1][1]
    c.run()
    assert order == ["b", "a"]
