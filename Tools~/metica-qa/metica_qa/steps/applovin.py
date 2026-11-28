"""3. AppLovin ads, while AppLovin is main. Logcat filter: showing."""

from metica_qa import patterns as P
from metica_qa.steps.base import Context, StepRun

SHORT = 20.0


def run(ctx: Context, r: StepRun) -> None:
    s = ctx.ensure_main(r, "AppLovin")
    t = ctx.cfg.timeout("applovin")
    required = ctx.cfg.applovin_required
    optional = [k for k in ctx.cfg.applovin_optional if k not in required]
    proof = []
    for key in required + optional:
        pat = P.APPLOVIN[key]
        ctx.ad_problem = ""
        if key == "banner_showing":
            wait = t
        else:
            wait = min(t, SHORT) if key in required else min(t, 3)
        found = s.wait_for(pat, wait)
        if not found and key in ("banner_showing", "max_banner"):
            found = ctx.show_ad(r, "banner", pat)
        if not found and key == "max_mrec" and "mrec" in ctx.cfg.formats:
            found = ctx.show_ad(r, "mrec", pat)
        if key in required:
            if ctx.record(r, pat, found, s, t, missing=ctx.ad_problem):
                proof += ctx.refs(s, found[:1])
        elif found:
            proof += ctx.refs(s, found[:1])
            r.note(f"Also seen: {pat.text} ({s.path.name}:{found[0][0].lineno}).")
        else:
            r.note(f"Optional, not seen: {pat.text}.")
    ctx.state.shot(r.key, "applovin", session_file=s.path.name, filter=P.FILTERS["applovin"], proof=proof)
