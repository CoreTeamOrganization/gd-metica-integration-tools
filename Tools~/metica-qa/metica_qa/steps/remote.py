"""4. Remote switch: the saved pref, then a relaunch that uses Metica.
Logcat search: as main. One screenshot per session."""

from metica_qa import patterns as P
from metica_qa.steps.base import Context, StepRun


def run(ctx: Context, r: StepRun) -> None:
    s1 = ctx.ensure_main(r, "AppLovin")
    saved = ctx.expect(r, P.REMOTE_SAVED_METICA, ctx.cfg.timeout("remote"))
    # "as main" shows the main-network line; the saved-pref line is in the summary and the raw log
    ctx.shoot(r, "remote_switch_session1", P.FILTERS["remote"], ctx.lines(s1.find(P.MAIN_ANY)[:1]))
    if not saved:
        return
    s2 = ctx.new_session("remote_relaunch")
    found = ctx.expect(r, P.MAIN_METICA, ctx.cfg.timeout("relaunch"))
    got = ctx.wait_main(s2, 0)
    if not found and got:
        net, pref, ln = got
        r.note(f"After the relaunch the app says: Using {net} as main AdNetwork ({pref}) "
               f"({s2.path.name}:{ln.lineno}).")
    ctx.shoot(r, "remote_switch_session2", P.FILTERS["remote"],
              ctx.lines(found[:1]) or ctx.lines(s2.find(P.MAIN_ANY)[:1]))
