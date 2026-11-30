"""The ad map: which ads the game showed, at which placement, and what happened just before.

Built from the AppLovin ads check's log (AppLovin MAX's own revenue lines, the same lines gd-analytics-autopilot's
src/admap.js reads) and Game Probe's notes. Saved in the shared GD game memory, in the same shape as
gd-play-core's rememberAds, so every GD tool sees it:
    ~/.gd-tools/game-memory/<package>.json   ads: [{k, type, placement, trigger, count, version, at}]
Later checks give it to Game Probe, so it goes straight to the ads.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import date
from pathlib import Path
from typing import Iterable, Optional

from metica_qa.logcat import LogLine

# from gd-analytics-autopilot src/admap.js
RE_UNITY = re.compile(r"\[AppLovin MAX\] Invoking event: On(Interstitial|Rewarded|RewardedInterstitial|Banner|MRec|AppOpen)"
                      r"(?:Ad)?RevenuePaidEvent(?:\.\s*Params:\s*(.*))?")
RE_NATIVE = re.compile(r"MaxAdRevenueListener\.onAdRevenuePaid\(.*?adUnitId=[\w-]+.*?format=(\w+)", re.I)
RE_PLACEMENT = re.compile(r"\bplacement:\s*([^,\]}]*)")
# Metica's own revenue line names the placement too
RE_METICA = re.compile(r"\[Metica\] (Banner|Interstitial|Rewarded|MRec) revenue paid - .*?(?:, Placement: (.*?))?\s*$")
TYPE = {"interstitial": "interstitial", "rewarded": "rewarded", "rewardedinterstitial": "rewarded", "banner": "banner",
        "mrec": "mrec", "appopen": "appopen", "inter": "interstitial", "app_open": "appopen", "leader": "banner"}
NOTE_WINDOW = 60.0   # s: a note this close before an ad is its trigger
MAX = 40


def memory_file(pkg: str) -> Path:
    root = Path(os.environ.get("GD_TOOLS_DIR") or (Path.home() / ".gd-tools"))
    return root / "game-memory" / f"{re.sub(r'[^\w.-]', '_', pkg)}.json"


def shows(lines: Iterable[LogLine]) -> list[dict]:
    """[{type, placement, line}] for each ad that paid revenue, from AppLovin's lines (Unity plugin first)."""
    unity, native, metica = [], [], []
    for ln in lines:
        m = RE_UNITY.search(ln.msg)
        if m:
            p = RE_PLACEMENT.search(m.group(2) or "")
            unity.append({"type": TYPE[m.group(1).lower()], "placement": (p.group(1).strip() or None) if p else None, "line": ln})
            continue
        m = RE_NATIVE.search(ln.msg)
        if m and m.group(1).lower() in TYPE:
            native.append({"type": TYPE[m.group(1).lower()], "placement": None, "line": ln})
            continue
        m = RE_METICA.search(ln.msg)
        if m:
            metica.append({"type": TYPE[m.group(1).lower()], "placement": (m.group(2) or "").strip() or None, "line": ln})
    return unity or native or metica


def trigger(notes: list[tuple[float, str]], at: Optional[float]) -> Optional[str]:
    """The last Game Probe note in the minute before the ad, or None (never guessed)."""
    if at is None:
        return None
    best = None
    for t, text in notes:
        if at - NOTE_WINDOW <= t <= at + 1:
            best = text
    return best


def build(lines: list[LogLine], notes: list[tuple[float, str]], to_epoch) -> list[dict]:
    """One entry per (type, placement): count and trigger. `to_epoch(line)` → epoch seconds, or None."""
    out: dict[tuple, dict] = {}
    for s in shows(lines):
        key = (s["type"], s["placement"])
        e = out.setdefault(key, {"type": s["type"], "placement": s["placement"], "trigger": None, "count": 0})
        e["count"] += 1
        if e["trigger"] is None:
            e["trigger"] = trigger(notes, to_epoch(s["line"]))
    return list(out.values())


def remember(pkg: str, ads: list[dict], version: Optional[str]) -> Path:
    """Merge into the shared game memory, the way gd-play-core's rememberAds does."""
    f = memory_file(pkg)
    try:
        m = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        m = {}
    m.setdefault("learned", [])
    m.setdefault("notBugs", [])
    lst = m.get("ads") or []
    for a in ads:
        k = f"{a['type']} {a.get('placement') or ''}".strip()
        old = next((x for x in lst if str(x.get("k", "")).lower() == k.lower()), None)
        lst = [x for x in lst if str(x.get("k", "")).lower() != k.lower()]
        lst.append({"k": k, "type": a["type"][:20], "placement": (a.get("placement") or None) and a["placement"][:80],
                    "trigger": ((a.get("trigger") or (old or {}).get("trigger") or "")[:200]) or None,
                    "count": int(a.get("count") or 0), "version": version or None, "at": date.today().isoformat()})
    m["ads"] = lst[-MAX:]
    m["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".part")
    tmp.write_text(json.dumps(m, indent=2), encoding="utf-8")
    tmp.replace(f)
    return f


def recall(pkg: str) -> list[dict]:
    try:
        return list(json.loads(memory_file(pkg).read_text(encoding="utf-8")).get("ads") or [])
    except (OSError, ValueError):
        return []


def prompt_block(ads: list[dict]) -> str:
    if not ads:
        return ""
    lines = [f"- {a['type']}" + (f", placement {a['placement']}" if a.get("placement") else "")
             + (f": {a['trigger']}" if a.get("trigger") else "") for a in ads]
    return "Where this game's ads were seen before (the ad map, from earlier checks):\n" + "\n".join(lines) + "\n"
