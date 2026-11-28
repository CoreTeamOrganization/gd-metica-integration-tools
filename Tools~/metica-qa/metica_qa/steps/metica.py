"""5. Metica ads, while Metica is main.
Logcat filters: revenue (every format), interstitial (LogImpressionEvent)."""

from metica_qa import patterns as P
from metica_qa.steps.base import Context, StepRun


def revenue_of(name: str):
    return lambda m: m.group(1) == name


def run(ctx: Context, r: StepRun) -> None:
    s = ctx.ensure_main(r, "Metica")
    proof = []
    for fmt in ctx.cfg.formats:
        if fmt not in P.REVENUE_NAME:
            continue
        name = P.REVENUE_NAME[fmt]
        where = revenue_of(name)
        ctx.ad_problem = ""
        # banners show by themselves; give one the ad timeout before asking for it
        found = s.wait_for(P.METICA_REVENUE, ctx.cfg.timeout("ad") if fmt == "banner" else 0, where=where)
        if not found:
            found = ctx.show_ad(r, fmt, P.METICA_REVENUE, where)
        label = f"[Metica] {name} revenue paid - AdUnit: …, Revenue: …, Network: …"
        if ctx.record(r, P.METICA_REVENUE, found, s, ctx.cfg.timeout("ad"), label=label,
                      missing=ctx.ad_problem):
            proof += ctx.refs(s, found[:1])
    ctx.state.shot(r.key, "metica_revenue", session_file=s.path.name, filter=P.FILTERS["revenue"], proof=proof)
    if "interstitial" in ctx.cfg.formats:
        imp = ctx.expect(r, P.METICA_IMPRESSION_INTERSTITIAL, ctx.cfg.timeout("impression"))
        ctx.state.shot(r.key, "metica_interstitial", session_file=s.path.name, filter=P.FILTERS["interstitial"],
                       proof=ctx.refs(s, imp[:1]))
