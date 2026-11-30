"""summary.md: pass/fail per step, device, Android and SDK versions, the proof lines."""

from __future__ import annotations

from datetime import datetime

from metica_qa.steps import KEYS

MAX_RAW = 260
MAX_REFS = 12


def code(s: str) -> str:
    s = s.replace("\n", " ")
    if len(s) > MAX_RAW:
        s = s[:MAX_RAW] + "…"
    return f"`` {s} ``" if "`" in s else f"`{s}`"


def _time(ts) -> str:
    try:
        return datetime.fromtimestamp(float(ts)).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    except (TypeError, ValueError, OSError):
        return "?"


def _took(step: dict) -> str:
    try:
        secs = int(step["ended"] - step["started"])
    except (KeyError, TypeError):
        return ""
    return f"{secs // 60}m {secs % 60:02d}s" if secs >= 60 else f"{secs}s"


def _camera(cam) -> str:
    if not cam:
        return "off (--no-camera): no screenshots"
    return f"Android Logcat {cam.get('logcat_package')} in Unity {cam.get('unity')} ({cam.get('platform')})"


def overall(data: dict) -> tuple[str, int, int, int]:
    steps = list(data.get("steps", {}).values())
    counted = [s for s in steps if s["status"] != "SKIP"]
    passed = sum(1 for s in counted if s["status"] == "PASS")
    skipped = len(steps) - len(counted)
    if data.get("interrupted"):
        word = "INTERRUPTED"
    elif data.get("aborted"):
        word = "ABORTED"
    else:
        word = "PASS" if counted and passed == len(counted) else "FAIL"
    return word, passed, len(counted), skipped


def render(data: dict) -> str:
    m = data.get("meta", {})
    dev = m.get("device", {})
    ver = data.get("versions", {})
    word, passed, counted, skipped = overall(data)
    out = [f"# Metica QA: {m.get('name') or m.get('package')}", ""]
    tail = f", {skipped} skipped" if skipped else ""
    out += [f"**Result: {word}** ({passed} of {counted} checks passed{tail})", ""]
    if data.get("aborted"):
        out += [f"Run stopped early: {data['aborted']}", ""]

    app = m.get("app_version") or "?"
    if m.get("version_code"):
        app += f" ({m['version_code']})"
    device = " ".join(x for x in (dev.get("manufacturer"), dev.get("model")) if x) or "?"
    if dev.get("serial"):
        device += f" ({dev['serial']})"
    android = dev.get("android") or "?"
    if dev.get("sdk"):
        android += f" (API {dev['sdk']})"
    used = m.get("driver_used") or []
    names = {"taps": "taps (fragile)", "home + back": "home + back to the game (app open)", "manual": "tester"}
    how = ", ".join(names.get(u, u) for u in used) or "not needed"
    rows = [
        ("Package", f"`{m.get('package')}`"),
        ("App version", app),
        ("Device", device),
        ("Android", android),
        ("GDMonetization", ver.get("gdmonetization") or "not in the log"),
        ("Metica SDK", ver.get("metica") or "not in the log"),
        ("Device time zone", dev.get("tz_offset") or "?"),
        ("Played by", m.get("player") or "?"),
        ("Ads shown by", how),
        ("Logcat Camera", _camera(m.get("camera"))),
        ("Started", _time(m.get("started"))),
        ("Finished", _time(data.get("finished"))),
    ]
    out += ["| | |", "|---|---|"] + [f"| {k} | {v} |" for k, v in rows] + [""]

    steps = data.get("steps", {})
    ordered = [steps[k] for k in KEYS if k in steps]
    out += ["## Checks", "", "| Check | Result | Time |", "|---|---|---|"]
    for s in ordered:
        out.append(f"| {s['title']} | {s['status']} | {_took(s)} |")
    out.append("")

    for s in ordered:
        out += [f"### {s['title']}: {s['status']}", ""]
        if s.get("skipped"):
            out.append(f"- Skipped: {s['skipped']}")
        if s.get("error"):
            out.append(f"- Stopped: {s['error']}")
        for c in s.get("checks", []):
            line = f"- {'PASS' if c['ok'] else 'FAIL'} {code(c['label'])}"
            if c.get("detail"):
                line += f": {c['detail']}"
            out.append(line)
            refs = c.get("refs", [])
            for rf in refs[:MAX_REFS]:
                out.append(f"  - {code(rf['raw'])} ({rf['file']}:{rf['line']})")
            if len(refs) > MAX_REFS:
                out.append(f"  - … {len(refs) - MAX_REFS} more")
        for n in s.get("notes", []):
            out.append(f"- Note: {n}")
        out.append("")

    flags = data.get("flags", [])
    out += ["## Flags", ""]
    if not flags:
        out.append("No error-level lines from the app.")
    for f in flags:
        times = f" ×{f['count']}" if f["count"] > 1 else ""
        out.append(f"- {f['level']} {f['tag']}: {code(f['msg'])}{times} ({f['ref']['file']}:{f['ref']['line']})")
    out.append("")

    ads = data.get("admap") or []
    if ads:
        out += ["## Ad map (from AppLovin ads, given to Game Probe in later checks)", "",
                "| Ad | Placement | Seen | Trigger |", "|---|---|---|---|"]
        out += [f"| {a['type']} | {a.get('placement') or ''} | {a.get('count', 0)} | {a.get('trigger') or ''} |" for a in ads]
        out.append("")
    adj = data.get("adjust")
    if adj:
        out += ["## Adjust revenue callbacks", "",
                f"{adj['matched']} of {adj['pairs']} Metica revenue lines have an accepted Adjust ad_revenue request; "
                f"{adj['unmatched_adjust']} Adjust request(s) without a Metica line. Pairs: adjust_matches.json; "
                "every request and response: adjust_wire.jsonl.", ""]

    shots = data.get("shots", [])
    out += ["## Screenshots", ""]
    if shots:
        out += ["| File | Check | Logcat search | Status |", "|---|---|---|---|"]
        for sh in shots:
            filt = f"`{sh['filter']}`" if sh.get("filter") else ""
            out.append(f"| {sh['file']} | {sh['step']} | {filt} | {sh['status']} |")
    else:
        out.append("None.")
    out.append("")

    cleanup = data.get("cleanup", [])
    if cleanup:
        out += ["## Cleanup", ""] + [f"- {name}: {res}" for name, res in cleanup] + [""]

    out += ["## Files", ""]
    for sess in data.get("sessions", []):
        pids = ", ".join(sess.get("pids", [])) or "none seen"
        out.append(f"- {sess['file']}: raw logcat, session \"{sess['label']}\", app pids {pids}")
    out += ["- run.json: everything above as data (used by `--resume`)", ""]
    return "\n".join(out)
