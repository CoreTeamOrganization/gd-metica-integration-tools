"""Metica ads, in the launch where Metica is main. Searches: revenue (every format), interstitial (LogImpressionEvent)."""

from metica_qa import admap
from metica_qa import patterns as P
from metica_qa.player import Goal
from metica_qa.steps.base import Context, StepRun


def revenue_of(name: str):
    return lambda m: m.group(1) == name


def metica_session(ctx: Context, r: StepRun, label: str):
    s = ctx.session
    if s is not None and s.main == "Metica" and not s.died():
        return s
    return ctx.launch_metica(r, label)


def run(ctx: Context, r: StepRun) -> None:
    s = metica_session(ctx, r, "metica")
    fmts = [f for f in ctx.cfg.formats_for("metica") if f in P.REVENUE_NAME]
    skipped = [f for f in P.REVENUE_NAME if f not in fmts]
    if skipped:
        r.note("Not tested (Metica does not show them in this game): " + ", ".join(skipped) + ".")
    goals = [Goal(f, P.METICA_REVENUE, where=revenue_of(P.REVENUE_NAME[f]), label=f) for f in fmts]
    if "interstitial" in fmts:
        goals.append(Goal("interstitial", P.METICA_IMPRESSION_INTERSTITIAL, label="impression"))
    ctx.play_until(r, "metica", goals)
    # Builds without AppLovin MAX's own revenue lines leave the ad map empty after AppLovin ads; Metica's revenue
    # lines name the placement too, so the map is filled (or added to) from them for the later checks.
    ads = admap.build(s.app_lines(), ctx.notes, ctx.epoch)
    if ads and not ctx.state.data.get("admap"):
        admap.remember(ctx.cfg.package, ads, ctx.state.data["meta"].get("app_version"))
        ctx.state.data["admap"] = ads
        r.note(f"Ad map: {len(ads)} placement(s) from Metica's revenue lines, for the next checks.")
    proof = []
    for g in goals:
        if g.label == "impression":
            continue
        label = f"[Metica] {P.REVENUE_NAME[g.fmt]} revenue paid - AdUnit: …, Revenue: …, Network: …"
        if ctx.record(r, g.pattern, g.found, s, ctx.cfg.minutes("metica") * 60, label=label, missing=g.problem):
            proof += ctx.lines(g.found[:1])
    ctx.shoot(r, "metica_revenue", P.FILTERS["revenue"], proof)
    imp = [g for g in goals if g.label == "impression"]
    if imp:
        g = imp[0]
        ctx.record(r, g.pattern, g.found, s, ctx.cfg.minutes("metica") * 60)
        ctx.shoot(r, "metica_interstitial", P.FILTERS["interstitial"], ctx.lines(g.found[:1]))
