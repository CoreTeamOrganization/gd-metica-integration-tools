"""1. Fresh start: pm clear, start the log, launch."""

from metica_qa import patterns as P
from metica_qa.steps.base import Context, Deadline, StepRun


def run(ctx: Context, r: StepRun) -> None:
    s = ctx.new_session("fresh", clear=True)
    dl = Deadline(ctx.cfg.timeout("fresh"))
    ctx.expect(r, P.SESSION_COUNT_1, dl.left())
    found = ctx.expect(r, P.MAIN_APPLOVIN_UNASSIGNED, dl.left())
    got = ctx.wait_main(s, 0)
    if not found and got:
        net, pref, ln = got
        r.note(f"The app says: Using {net} as main AdNetwork ({pref}) ({s.path.name}:{ln.lineno}).")
