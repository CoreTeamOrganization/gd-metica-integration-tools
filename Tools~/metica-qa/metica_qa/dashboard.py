"""The Metica dashboard card for a test ID (SmartFloors > Integration testing), screenshotted with a saved login.

    metica-qa dashboard-login --config games/<pkg>.yaml     opens a browser: log in, then press Enter here
    (the login is saved to `dashboard.state`, default storage_state.json, gitignored)

Checks the card's own text: "<Trial|Holdout> passed" and "5 / 5 impressions". The card can take a few minutes to
update after the last impression, so the page is reloaded until it passes or the wait is over.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable, Optional

WAIT = 240.0      # s for the card to pass after the last ad
RELOAD = 30.0
TITLE = {"trial": "Trial", "holdout": "Holdout"}


class DashboardError(RuntimeError):
    pass


def _playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise DashboardError("Playwright is not installed: pip install playwright && python -m playwright install chromium") from None
    return sync_playwright


def settings(cfg) -> tuple[Optional[str], Path]:
    d = cfg.data.get("dashboard") or {}
    state = Path(d.get("state") or "storage_state.json").expanduser()
    if not state.is_absolute() and cfg.path is not None:
        state = Path(cfg.path).parent / state
    return d.get("url"), state


def login(cfg, wait_for_enter: Callable[[], None] = input) -> Path:
    url, state = settings(cfg)
    if not url:
        raise DashboardError("Set dashboard.url in the game config (the game's SmartFloors > Integration testing page).")
    with _playwright()() as p:
        b = p.chromium.launch(headless=False)
        ctx = b.new_context()
        page = ctx.new_page()
        page.goto(url)
        wait_for_enter()
        state.parent.mkdir(parents=True, exist_ok=True)
        ctx.storage_state(path=str(state))
        b.close()
    return state


class Dashboard:
    def __init__(self, cfg, say: Callable[[str], None] = print):
        self.url, self.state = settings(cfg)
        self.say = say
        if not self.url:
            raise DashboardError("dashboard.url is not set in the game config")
        if not self.state.is_file():
            raise DashboardError(f"no saved Metica login ({self.state}): run metica-qa dashboard-login first")
        _playwright()

    def capture(self, group: str, path: Path, wait: float = WAIT) -> dict:
        title = TITLE[group]
        with _playwright()() as p:
            b = p.chromium.launch()
            ctx = b.new_context(storage_state=str(self.state), viewport={"width": 1440, "height": 1000},
                                device_scale_factor=2)
            page = ctx.new_page()
            try:
                end = time.monotonic() + wait
                while True:
                    page.goto(self.url, wait_until="networkidle", timeout=60_000)
                    if re.search(r"log.?in|sign.?in|auth", page.url, re.I):
                        raise DashboardError("the saved Metica login has expired: run metica-qa dashboard-login again")
                    for name in ("SmartFloors", "Integration testing"):
                        try:
                            page.get_by_text(name, exact=False).first.click(timeout=4000)
                            page.wait_for_load_state("networkidle", timeout=20_000)
                        except Exception:  # noqa: BLE001 — the URL may already be that page
                            pass
                    card = self._card(page, title)
                    text = card.inner_text() if card is not None else ""
                    passed = bool(re.search(rf"{title}\s+passed", text, re.I))
                    imps = re.search(r"(\d+)\s*/\s*(\d+)\s*impressions", text, re.I)
                    full = bool(imps and imps.group(1) == imps.group(2) and int(imps.group(1)) >= 5)
                    if (passed and full) or time.monotonic() >= end:
                        break
                    self.say(f"  dashboard: {title} card not passed yet, reloading in {RELOAD:.0f} s")
                    time.sleep(RELOAD)
                if card is None:
                    raise DashboardError(f"no {title} card with impressions on {page.url}")
                card.screenshot(path=str(path))
                return {"text": text[:400], "passed": passed, "impressions": imps.group(0) if imps else None,
                        "impressions_ok": full, "url": page.url}
            finally:
                b.close()

    @staticmethod
    def _card(page, title: str):
        """The smallest block that names the group and its impressions."""
        loc = page.locator("div,section,article").filter(has_text=re.compile(title, re.I)) \
            .filter(has_text=re.compile(r"impressions", re.I))
        best, area = None, None
        for i in range(min(loc.count(), 60)):
            el = loc.nth(i)
            box = el.bounding_box()
            if not box or box["width"] < 40 or box["height"] < 40:
                continue
            a = box["width"] * box["height"]
            if area is None or a < area:
                best, area = el, a
        return best
