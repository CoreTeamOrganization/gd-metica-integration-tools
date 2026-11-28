"""6. 5x5 test: 5 interstitials + 5 rewarded, as the Trial user and as the Holdout user.

The test user id is a system property the Metica init reads:
    adb shell setprop debug.metica.test_user_id "metica-force-test"
It is set before a relaunch (no pm clear: that would drop the saved Metica
remote switch) and reset to "" when the step ends.
"""

from metica_qa import patterns as P
from metica_qa.state import PENDING_DASHBOARD
from metica_qa.steps.base import Context, StepRun
from metica_qa.steps.metica import revenue_of

COUNT = 5
GROUPS = ("trial", "holdout")


def run(ctx: Context, r: StepRun) -> None:
    prop = ctx.cfg.test_user_prop
    try:
        for group in GROUPS:
            _one_group(ctx, r, prop, group)
    finally:
        ctx.adb.setprop(prop, "")


def _one_group(ctx: Context, r: StepRun, prop: str, group: str) -> None:
    G = group.title()
    uid = ctx.cfg.test_user_ids[group]
    ctx.say(f"  {G}: setprop {prop} {uid}")
    ctx.adb.setprop(prop, uid)
    got = ctx.adb.getprop(prop)
    if not r.add(f"{G}: setprop {prop} \"{uid}\"", got == uid, "" if got == uid else f"getprop returns {got!r}"):
        return
    s = ctx.new_session(f"5x5_{group}")
    main = ctx.wait_main(s, ctx.cfg.timeout("relaunch"))
    if main is None or main[0] != "Metica":
        said = f"it says {main[0]} ({s.path.name}:{main[2].lineno})" if main else \
            ctx.why_missing(s, P.MAIN_ANY, ctx.cfg.timeout("relaunch"))
        r.add(f"{G}: {P.MAIN_METICA.text}", False, said)
        return
    if any(uid in ln.msg for ln in s.app_lines()):
        r.note(f"{G}: '{uid}' appears in the app log.")
    else:
        r.note(f"{G}: '{uid}' is not in the app log; the Metica dashboard confirms the group (build step 4).")
    proof = []
    for fmt in ("interstitial", "rewarded"):
        name = P.REVENUE_NAME[fmt]
        where = revenue_of(name)
        ctx.ad_problem = ""
        for _ in range(COUNT):
            have = len(s.find(P.METICA_REVENUE, where=where))
            if have >= COUNT:
                break
            ctx.say(f"  {G}: {name} {have + 1} of {COUNT}")
            if not ctx.show_ad(r, fmt, P.METICA_REVENUE, where):
                break
        found = s.find(P.METICA_REVENUE, where=where)
        ctx.record(r, P.METICA_REVENUE, found, s, ctx.cfg.timeout("ad"), count=COUNT,
                   label=f"{G}: {COUNT} × [Metica] {name} revenue paid", missing=ctx.ad_problem)
        proof += ctx.refs(s, found)
    ctx.state.shot(r.key, f"5x5_{group}_revenue", session_file=s.path.name, filter=P.FILTERS["revenue"],
                   proof=proof)
    ctx.state.shot(r.key, f"5x5_{group}_dashboard", session_file=None, filter=None, proof=[], kind="dashboard",
                   status=PENDING_DASHBOARD)
