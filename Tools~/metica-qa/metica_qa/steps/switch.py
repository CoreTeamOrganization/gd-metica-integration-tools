"""Metica remote switch: the saved pref, then a relaunch that starts on Metica (with the retry rule).
Searches: Remote Switch, as main."""

from metica_qa import patterns as P
from metica_qa.steps.base import Context, StepRun


def run(ctx: Context, r: StepRun) -> None:
    s1 = ctx.new_session("switch")
    if ctx.build_logs("remote_saved") is False:
        gd = ((ctx.state.data["meta"].get("build") or {}).get("gdsdk")) or "this GD SDK"
        saved = []
        spec = ctx.cfg.data.get("remote_fetch_line")
        if spec:
            # the Remote Config fetch as this game logs it, and the UseMetica value the SDK read from it
            r.note(f"This build ({gd}) never logs 'Remote Switch saved': the fetch is shown by the game's own line.")
            fetched = ctx.expect(r, P.custom("remote_fetch_line", spec), ctx.cfg.timeout("remote"))
            ctx.shoot(r, "metica_remote_fetch", spec.get("search") or spec["regex"], ctx.lines(fetched[:1]))
            # the SDK logs UseMetica's value only on the first fetch after a data clear ("1st RemoteValue"): extra
            # proof when this launch has it, never a failure when it does not
            use = s1.wait_for(P.REMOTE_USE_METICA, 5)
            if use:
                ctx.record(r, P.REMOTE_USE_METICA, use, s1, 5)
                ctx.shoot(r, "metica_remote_use_metica", P.FILTERS["use_metica"], ctx.lines(use[:1]))
            else:
                r.note("UseMetica's value is logged only on the first fetch after a data clear; not in this launch.")
            saved = fetched
        else:
            r.note(f"This build ({gd}) never logs 'Remote Switch saved', so only the relaunch on Metica is checked.")
    else:
        saved = ctx.expect(r, P.REMOTE_SAVED_METICA, ctx.cfg.timeout("remote"))
        ctx.shoot(r, "metica_remote_switch", P.FILTERS["switch"], ctx.lines(saved[:1]))
    s2 = ctx.launch_metica(r, "switch_relaunch")
    found = s2.find(P.MAIN_METICA)
    ctx.record(r, P.MAIN_METICA, found, s2, ctx.cfg.timeout("relaunch"))
    ctx.shoot(r, "metica_as_main", P.FILTERS["remote"], ctx.lines(found[:1]))
    if s1 is not s2 and not saved and ctx.build_logs("remote_saved") is not False:
        r.note("The saved-pref line was not in this launch; Metica was still main after the relaunch.")
