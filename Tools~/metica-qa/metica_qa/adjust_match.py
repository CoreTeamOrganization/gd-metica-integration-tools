"""Pair each Metica revenue line with the Adjust ad_revenue request that reported it.

A pair: the same amount at 6 decimals (0.006855222 and 0.006855 match), sent within the window after the Metica line
(default -0.5 to +3 s), from this game. Times: Adjust's created_at is the phone clock with its zone, like logcat,
so those two are compared directly; without it, the request's capture time (this computer's clock) is compared to
the log line moved onto this computer's clock with the measured offset.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Callable, Optional
from urllib.parse import parse_qsl, urlparse

AMOUNT_TOLERANCE = 5e-7   # half of the 6th decimal
ACCEPTED = (200, 202)
_CREATED = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z?([+-]\d{4})$")


def created_epoch(s: str) -> Optional[float]:
    """Adjust created_at, e.g. 2026-11-29T15:02:44.712Z+0500 (local time, a literal Z, then the offset)."""
    m = _CREATED.match((s or "").strip())
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + m.group(2), "%Y-%m-%dT%H:%M:%S.%f%z" if "." in m.group(1)
                                 else "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except ValueError:
        return None


def _params(req: dict) -> dict:
    out = {q.get("name"): q.get("value") for q in req.get("queryString") or [] if q.get("name")}
    post = req.get("postData") or {}
    for p in post.get("params") or []:
        if p.get("name"):
            out[p["name"]] = p.get("value")
    if post.get("text") and "=" in post["text"]:
        out.update(dict(parse_qsl(post["text"], keep_blank_values=True)))
    return out


def _har_time(s: str) -> Optional[float]:
    try:
        return datetime.fromisoformat((s or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def ad_revenue(entries: list[dict], package: str) -> list[dict]:
    """The game's Adjust ad_revenue requests from HAR entries, in send order."""
    out = []
    for e in entries:
        req = e.get("request") or {}
        url = req.get("url") or ""
        host = urlparse(url).hostname or ""
        if "adjust" not in host:
            continue
        p = _params(req)
        if not (url.rstrip("/").endswith("/ad_revenue") or "ad_revenue_network" in p):
            continue
        if p.get("package_name") and p["package_name"] != package:
            continue
        try:
            revenue = float(p.get("revenue"))
        except (TypeError, ValueError):
            continue
        resp = e.get("response") or {}
        out.append({"url": url, "method": req.get("method"), "revenue": revenue, "currency": p.get("currency"),
                    "network": p.get("ad_revenue_network"), "unit": p.get("ad_revenue_unit"),
                    "placement": p.get("ad_revenue_placement"), "created_at": p.get("created_at"),
                    "created": created_epoch(p.get("created_at") or ""), "sent": _har_time(e.get("startedDateTime")),
                    "status": resp.get("status"), "response": ((resp.get("content") or {}).get("text") or "")[:300]})
    out.sort(key=lambda a: a["sent"] or a["created"] or 0)
    return out


def match(metica: list, adjust: list[dict], phone_epoch: Callable, host_epoch: Callable,
          window: tuple[float, float] = (-0.5, 3.0)) -> tuple[list[dict], list[dict]]:
    """metica: [(LogLine, revenue match)] → ([{line, format, amount, adjust|None, after, ok}], unmatched adjust)."""
    used: set[int] = set()
    pairs = []
    for ln, m in sorted(metica, key=lambda x: x[0].lineno):
        amount = float(m.group(3))
        t_phone, t_host = phone_epoch(ln), host_epoch(ln)
        best = None
        for i, a in enumerate(adjust):
            if i in used or abs(round(a["revenue"], 6) - round(amount, 6)) > AMOUNT_TOLERANCE:
                continue
            if a["created"] is not None and t_phone is not None:
                dt = a["created"] - t_phone
            elif a["sent"] is not None and t_host is not None:
                dt = a["sent"] - t_host
            else:
                continue
            if window[0] <= dt <= window[1] and (best is None or abs(dt) < abs(best[1])):
                best = (i, dt)
        a = None
        if best is not None:
            used.add(best[0])
            a = adjust[best[0]]
        pairs.append({"line": ln, "format": m.group(1), "amount": amount, "network": m.group(4), "adjust": a,
                      "after": None if best is None else round(best[1], 3),
                      "ok": a is not None and a["status"] in ACCEPTED})
    return pairs, [a for i, a in enumerate(adjust) if i not in used]
