"""Trial test ID and Holdout test ID: 5 interstitials + 5 rewarded with each Metica test user.

    adb shell setprop debug.metica.test_user_id "metica-force-test"
The ID is set before a relaunch (no pm clear: that would drop the saved Metica switch) and reset to "" after the
Holdout check (the runner's cleanup also resets it however the run ends). Search: revenue.
"""

from metica_qa import patterns as P
from metica_qa.player import Goal
from metica_qa.state import PENDING_DASHBOARD
from metica_qa.steps.base import Context, StepRun
from metica_qa.steps.metica import revenue_of


def _one(ctx: Context, r: StepRun, group: str) -> None:
    fmts = [f for f in ("interstitial", "rewarded") if f in ctx.cfg.formats_for("metica")]
    if not fmts:
        r.skip("Metica shows no interstitial or rewarded ads in this game (networks.metica).")
        return
    prop = ctx.cfg.test_user_prop
    uid = ctx.cfg.test_user_ids[group]
    ctx.say(f"  setprop {prop} {uid}")
    ctx.adb.setprop(prop, uid)
    got = ctx.adb.getprop(prop)
    if not r.add(f'setprop {prop} "{uid}"', got == uid, "" if got == uid else f"getprop returns {got!r}"):
        return
    s = ctx.launch_metica(r, group)
    if any(uid in ln.msg for ln in s.app_lines()):
        r.note(f"'{uid}' appears in the app log.")
    else:
        r.note(f"'{uid}' is not in the app log; the Metica dashboard confirms the group.")
    goals = [Goal(f, P.METICA_REVENUE, count=ctx.cfg.count(f), where=revenue_of(P.REVENUE_NAME[f]), label=f)
             for f in fmts]
    if len(fmts) < 2:
        r.note(f"Only {fmts[0]} is tested: Metica shows no {'rewarded' if fmts == ['interstitial'] else 'interstitial'} "
               "ads in this game.")
    ctx.play_until(r, group, goals)
    proof = []
    for g in goals:
        ctx.record(r, g.pattern, g.found, s, ctx.cfg.minutes(group) * 60, count=g.count,
                   label=f"{g.count} × [Metica] {P.REVENUE_NAME[g.fmt]} revenue paid", missing=g.problem)
        proof += ctx.lines(g.found[:g.count])
    ctx.shoot(r, f"{group}_revenue", P.FILTERS["revenue"], proof)
    ctx.dashboard(r, group)


def run_trial(ctx: Context, r: StepRun) -> None:
    _one(ctx, r, "trial")


def run_holdout(ctx: Context, r: StepRun) -> None:
    try:
        _one(ctx, r, "holdout")
    finally:
        ctx.adb.setprop(ctx.cfg.test_user_prop, "")


__all__ = ["run_trial", "run_holdout", "PENDING_DASHBOARD"]
