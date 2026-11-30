"""Adjust revenue callbacks, from the real requests.

The test copy of the game (capture certificate built in, data starts empty) is installed, its traffic goes over the
USB cable to gd-analytics-autopilot's traffic reader, and Game Probe plays Metica ads. Each Metica revenue line in the
log is paired with the Adjust POST /ad_revenue that reported it, and the server's answer is checked.
Search: revenue. Files: adjust_wire.jsonl (every request and response), adjust_matches.json.
"""

import json

from metica_qa import adjust_match
from metica_qa import patterns as P
from metica_qa.player import Goal
from metica_qa.state import safe
from metica_qa.steps.base import Context, StepError, StepRun
from metica_qa.steps.metica import revenue_of

PENDING_REQUESTS = "pending: pick the request view (GD Analytics Validator Events Timeline or Traffic Inspector)"


def run(ctx: Context, r: StepRun) -> None:
    if ((ctx.state.data["meta"].get("build") or {}).get("pairip")):
        raise StepError("PairIP-protected build: gd-analytics-autopilot cannot make its test copy, so the Adjust "
                        "requests cannot be read. Use a build from Unity or CI without PairIP.")
    t = ctx.traffic_for()
    ctx.end_session()
    t.check()
    t.prepare()
    r.add("Test copy with the capture certificate built in", True, t.prepare_note)
    t.start()
    t.route()
    try:
        s = ctx.launch_metica(r, "adjust")
        fmts = [f for f in ctx.cfg.formats if f in P.REVENUE_NAME]
        goals = [Goal(f, P.METICA_REVENUE, where=revenue_of(P.REVENUE_NAME[f]), label=f) for f in fmts]
        ctx.play_until(r, "adjust", goals)
    finally:
        t.unroute()
        t.stop()

    metica = s.find(P.METICA_REVENUE)
    if not metica:
        raise StepError("No Metica revenue line in this session, so there is nothing to match.")
    adjust = adjust_match.ad_revenue(t.entries(), ctx.cfg.package)
    window = tuple(ctx.cfg.data.get("adjust_window") or (-0.5, 3.0))
    pairs, extra = adjust_match.match(metica, adjust, ctx.phone_epoch, ctx.epoch, window)
    for p in pairs:
        a = p["adjust"]
        label = f"{p['format']} {p['amount']} → Adjust POST /ad_revenue"
        if a is None:
            r.add(label, False, f"no Adjust ad_revenue with the same amount within {window[0]:+.1f} to {window[1]:+.1f} s",
                  ctx.refs(s, [(p["line"], None)]))
        else:
            detail = f"sent {p['after']:+.2f} s after, answer {a['status']}"
            if (a.get("network") or "").lower() != (p.get("network") or "").lower():
                detail += f"; network differs: Metica {p['network']}, Adjust {a.get('network')}"
            r.add(label, p["ok"], detail, ctx.refs(s, [(p["line"], None)]))
    if extra:
        r.note(f"{len(extra)} Adjust ad_revenue request(s) with no Metica line: "
               + ", ".join(f"{a['revenue']} ({a.get('network')})" for a in extra[:6]))
    doc = [{"format": p["format"], "amount": p["amount"], "log": f"{s.path.name}:{p['line'].lineno}",
            "after": p["after"], "ok": p["ok"], "adjust": p["adjust"]} for p in pairs]
    (ctx.state.folder / "adjust_matches.json").write_text(json.dumps({"pairs": doc, "unmatched_adjust": extra},
                                                                     indent=1), encoding="utf-8")
    ctx.state.data["adjust"] = {"pairs": len(pairs), "matched": sum(1 for p in pairs if p["ok"]),
                                "unmatched_adjust": len(extra)}
    ctx.shoot(r, "adjust_metica_revenue", P.FILTERS["revenue"], [p["line"] for p in pairs if p["adjust"]])
    ctx.state.shot(r.key, safe("adjust_requests"), session_file=None, filter=None,
                   proof=[{"file": "adjust_wire.jsonl", "line": 0, "raw": f"{a['url']} {a['revenue']}"}
                          for a in (p["adjust"] for p in pairs) if a], kind="traffic", status=PENDING_REQUESTS)
