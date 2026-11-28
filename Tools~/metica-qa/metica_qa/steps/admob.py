"""2. AdMob ads, while AppLovin is main. Logcat filter: [admob]."""

from metica_qa import patterns as P
from metica_qa.steps.base import Context, StepRun

SHORT = 15.0   # s to wait passively before asking for the ad


def run(ctx: Context, r: StepRun) -> None:
    s = ctx.ensure_main(r, "AppLovin")
    t = ctx.cfg.timeout("admob")
    proof = []
    for key in ctx.cfg.admob_required:
        pat = P.ADMOB[key]
        ctx.ad_problem = ""
        found = s.wait_for(pat, t if key == "init" else min(t, SHORT))
        if not found and key == "banner_loaded":
            found = ctx.show_ad(r, "banner", pat)
        if not found and key == "appopen_showed":
            found = ctx.show_ad(r, "app_open", pat)
        if ctx.record(r, pat, found, s, t, missing=ctx.ad_problem):
            proof += ctx.refs(s, found[:1])
    ctx.state.shot(r.key, "admob", session_file=s.path.name, filter=P.FILTERS["admob"], proof=proof)
