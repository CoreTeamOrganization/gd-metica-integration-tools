import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from metica_qa.config import Config  # noqa: E402
from fake_device import PKG  # noqa: E402

_real_sleep = time.sleep

FAST = {
    "pid_poll": 0.02,
    "timeouts": {"fresh": 3, "relaunch": 3, "admob": 1, "applovin": 1, "remote": 2, "ad": 1, "ad_manual": 3,
                 "ad_close": 3, "impression": 1},
    "watch": {"interstitial": 0, "rewarded": 0, "app_open": 0},
    "qa_hook": {"ready_wait": 0.3},
    "app_open_background": 0,
    "retries": {"no_fill": 2},
    "taps": {"interstitial": [[10, 10, 0]], "rewarded": [[20, 20, 0]], "mrec": [[30, 30, 0]],
             "banner": [[40, 40, 0]]},
}


@pytest.fixture(autouse=True)
def fast_sleep(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: _real_sleep(min(s, 0.02)))


@pytest.fixture
def make_cfg():
    def make(**over):
        data = {"package": PKG, "name": "Animal Makeover ASMR"}
        data.update(FAST)
        data.update(over)
        return Config.load(None, data)
    return make


@pytest.fixture
def fixtures():
    return HERE / "fixtures"
