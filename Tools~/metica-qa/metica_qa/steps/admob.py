"""AdMob ads. Data cleared, AppLovin's hosts refused at the proxy for the whole session, so AppLovin cannot start and
the game falls back to AdMob. No APK patch. Search: [admob]."""

from metica_qa import patterns as P
from metica_qa.player import Goal
from metica_qa.steps.base import Context, StepRun

SHOW = {"init": None, "banner_loaded": "banner", "appopen_showed": "app_open"}


def run(ctx: Context, r: StepRun) -> None:
    cfg = ctx.cfg
    proxy = ctx.route_proxy()
    try:
        proxy.block(cfg.data["applovin_hosts"])
        s = ctx.new_session("admob", clear=True)
        got = ctx.wait_main(s, cfg.timeout("fresh"))
        if got:
            r.note(f"The game says: Using {got[0]} as main AdNetwork ({got[1]}) ({s.path.name}:{got[2].lineno}).")
        goals = []
        missing = [f for f in ("banner", "app_open") if f not in cfg.formats_for("admob")]
        if missing:
            r.note("Not tested (AdMob does not show them in this game): " + ", ".join(missing) + ".")
        for key in cfg.admob_required:
            fmt = SHOW.get(key)
            goals.append(Goal(fmt or "banner", P.ADMOB[key], label=key))
        # init needs no ad: wait for it before asking for any
        s.wait_for(P.ADMOB["init"], cfg.timeout("admob"))
        ctx.play_until(r, "admob", goals)
        proof = []
        for g in goals:
            if ctx.record(r, g.pattern, g.found, s, cfg.minutes("admob") * 60, missing=g.problem):
                proof += ctx.lines(g.found[:1])
        r.note(f"AppLovin's hosts were refused {sum(proxy.refused_count(h) for h in cfg.data['applovin_hosts'])} time(s).")
        ctx.shoot(r, "admob", P.FILTERS["admob"], proof)
    finally:
        ctx.unroute_proxy()
