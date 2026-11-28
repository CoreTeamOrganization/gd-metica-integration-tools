"""Checks that read a whole session: error-level lines, SDK versions, and the
offline `metica-qa check <logfile>` report."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Optional

from metica_qa import patterns as P
from metica_qa.logcat import LogLine, find, read_file

_DIGITS = re.compile(r"\d+")
MAX_FLAGS = 40


def ref(file: str, ln: LogLine) -> dict:
    return {"file": file, "line": ln.lineno, "raw": ln.raw}


def scan_flags(lines: Iterable[LogLine], file: str) -> list[dict]:
    """Error/fatal lines and known integration warnings, one entry per distinct message."""
    seen: dict[tuple, dict] = {}
    for ln in lines:
        missing = P.MISSING_ADAPTERS.match(ln.tag, ln.msg) is not None
        if ln.level not in ("E", "F") and not missing:
            continue
        key = (ln.level, ln.tag, _DIGITS.sub("#", ln.msg)[:160])
        if key in seen:
            seen[key]["count"] += 1
            continue
        seen[key] = {"level": ln.level, "tag": ln.tag, "msg": ln.msg[:300], "count": 1,
                     "kind": "missing_adapters" if missing else "error", "ref": ref(file, ln)}
    # known integration problems first, then by how often they happened
    return sorted(seen.values(), key=lambda f: (f["kind"] != "missing_adapters", -f["count"]))


def merge_flags(groups: Iterable[list[dict]]) -> list[dict]:
    merged: dict[tuple, dict] = {}
    for flags in groups:
        for f in flags:
            key = (f["level"], f["tag"], _DIGITS.sub("#", f["msg"])[:160])
            if key in merged:
                merged[key]["count"] += f["count"]
            else:
                merged[key] = dict(f)
    out = sorted(merged.values(), key=lambda f: (f["kind"] != "missing_adapters", -f["count"]))
    return out[:MAX_FLAGS]


def _clean_version(v: str) -> str:
    return v.rstrip(".,;:)")


def read_versions(lines: Iterable[LogLine]) -> dict:
    lines = list(lines)
    out = {}
    for key, pat in (("gdmonetization", P.GDSDK_VERSION), ("metica", P.METICA_VERSION)):
        hit = find(lines, pat)
        if hit:
            out[key] = _clean_version(hit[0][1].group(1))
    return out


def check_file(path: Path, pids: Optional[set] = None) -> dict:
    """Every pattern against one raw logcat file (for `metica-qa check`)."""
    lines = read_file(path)
    if pids:
        lines = [ln for ln in lines if ln.pid in pids]
    rows = []
    for pat in P.ALL:
        hits = find(lines, pat)
        other = [] if hits or pat.tag is None else \
            [ln for ln in lines if ln.tag != pat.tag and pat.match_any_tag(ln.msg)]
        rows.append({"pattern": pat, "count": len(hits), "first": hits[0][0] if hits else None,
                     "other_tag": other[0] if other else None})
    return {"lines": len(lines), "rows": rows, "flags": scan_flags(lines, Path(path).name),
            "versions": read_versions(lines)}
