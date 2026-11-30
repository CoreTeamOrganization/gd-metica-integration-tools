"""AppLovin ads, on a build with Metica on in Firebase Remote Config.

Data cleared. Game Probe accepts the privacy policy. The proxy fails Firebase Remote Config until the game has
picked its main network (Wi-Fi stays on), so the Metica value does not arrive and the game starts on AppLovin. Then everything goes through: AppLovin shows its ads, and the
remote fetch saves Metica for the next launch. Every ad that pays revenue goes into the ad map.
Searches: [SDK], showing.
"""

import time

from metica_qa import admap
from metica_qa import patterns as P
from metica_qa.player import Goal
from metica_qa.steps.base import Context, Deadline, StepRun


def _applovin(name):
    names = {"interstitial": ("Interstitial",), "rewarded": ("Rewarded", "RewardedInterstitial"),
             "app_open": ("AppOpen",)}[name]
    return lambda m: m.group(1) in names


def run(ctx: Context, r: StepRun) -> None:
    cfg = ctx.cfg
    hold = float(cfg.data.get("remote_block_seconds") or 10)
    proxy = ctx.route_proxy()
    try:
        proxy.block(cfg.data["remote_config_hosts"])
        t0 = time.monotonic()
        # pm clear, launch, Game Probe accepts the privacy policy (the GD SDK starts only after it)
        s = ctx.new_session("applovin", clear=True)
        dl = Deadline(cfg.timeout("fresh"))
        count = ctx.expect(r, P.SESSION_COUNT_1, dl.left())
        # Remote Config stays blocked until the game has picked its main network: the fetch starts only after the
        # privacy policy, so a fixed hold from the launch can end before it
        got = ctx.wait_main(s, dl.left())
        main = s.find(P.MAIN_APPLOVIN_UNASSIGNED)
        ctx.record(r, P.MAIN_APPLOVIN_UNASSIGNED, main, s, cfg.timeout("fresh"))
        left = hold - (time.monotonic() - t0)
        if left > 0:
            time.sleep(left)
        proxy.block([])
        held = time.monotonic() - t0
        r.note(f"Firebase Remote Config was refused {proxy.refused_count('firebaseremoteconfig')} time(s) in the "
               f"first {held:.0f} s (until the main network was chosen), then let through.")
        ctx.shoot(r, "applovin_sdk", P.FILTERS["sdk"], ctx.lines(count[:1] + main[:1]))
        if got and got[0] != "AppLovin":
            r.note(f"The game started on {got[0]} ({s.path.name}:{got[2].lineno}) with Remote Config blocked.")
            return
    finally:
        ctx.unroute_proxy()

    # only the formats AppLovin shows in this game (networks.applovin)
    fmts = cfg.formats_for("applovin")
    required = cfg.applovin_required
    goals = [Goal("banner", P.APPLOVIN[k], label=k) for k in required]
    if "mrec" in fmts:
        goals.append(Goal("mrec", P.APPLOVIN["max_mrec"], label="max_mrec"))
    for fmt in ("interstitial", "rewarded", "app_open"):
        if fmt in fmts:
            goals.append(Goal(fmt, P.APPLOVIN_REVENUE, where=_applovin(fmt), label=f"applovin_{fmt}"))
    skipped = [f for f in ("banner", "mrec", "interstitial", "rewarded", "app_open") if f not in fmts]
    if skipped:
        r.note("Not tested (AppLovin does not show them in this game): " + ", ".join(skipped) + ".")
    ctx.play_until(r, "applovin", goals)

    proof = []
    for g in goals:
        if g.label in required:
            if ctx.record(r, g.pattern, g.found, s, cfg.minutes("applovin") * 60, missing=g.problem):
                proof += ctx.lines(g.found[:1])
        elif g.found:
            if g.label == "max_mrec":
                proof += ctx.lines(g.found[:1])
            r.note(f"Also seen: {g.fmt} ({s.path.name}:{g.found[0][0].lineno}).")
        else:
            r.note(f"Not seen: AppLovin {g.fmt}"
                   + (" (its revenue line needs AppLovin MAX verbose logging in the build)." if g.pattern is P.APPLOVIN_REVENUE else "."))
    ctx.shoot(r, "applovin_showing", P.FILTERS["applovin"], proof)

    ads = admap.build(s.app_lines(), ctx.notes, ctx.epoch)
    if ads:
        f = admap.remember(cfg.package, ads, ctx.state.data["meta"].get("app_version"))
        ctx.state.data["admap"] = ads
        r.note(f"Ad map: {len(ads)} placement(s) saved for the next checks and other GD tools ({f}).")
    else:
        r.note("Ad map: no AppLovin revenue line with a format was seen, so nothing to map.")
