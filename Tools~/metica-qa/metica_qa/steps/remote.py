"""4. Remote switch: the saved pref, then a relaunch that uses Metica.
Logcat filter: as main. One screenshot per session."""

from metica_qa import patterns as P
from metica_qa.steps.base import Context, StepRun


def run(ctx: Context, r: StepRun) -> None:
    s1 = ctx.ensure_main(r, "AppLovin")
    saved = ctx.expect(r, P.REMOTE_SAVED_METICA, ctx.cfg.timeout("remote"))
    proof1 = ctx.refs(s1, s1.find(P.MAIN_ANY)[:1]) + ctx.refs(s1, saved[:1])
    ctx.state.shot(r.key, "remote_switch_session1", session_file=s1.path.name, filter=P.FILTERS["remote"],
                   proof=proof1)
    if not saved:
        return
    s2 = ctx.new_session("remote_relaunch")
    found = ctx.expect(r, P.MAIN_METICA, ctx.cfg.timeout("relaunch"))
    got = ctx.wait_main(s2, 0)
    if not found and got:
        net, pref, ln = got
        r.note(f"After the relaunch the app says: Using {net} as main AdNetwork ({pref}) "
               f"({s2.path.name}:{ln.lineno}).")
    ctx.state.shot(r.key, "remote_switch_session2", session_file=s2.path.name, filter=P.FILTERS["remote"],
                   proof=ctx.refs(s2, found[:1]))
