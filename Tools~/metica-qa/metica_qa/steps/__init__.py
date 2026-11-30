"""The QA checks, in the order they run."""

from __future__ import annotations

from metica_qa.steps import adjust, admob, applovin, metica, switch, testids

STEPS = [
    ("applovin", "AppLovin ads", applovin.run),
    ("admob", "AdMob ads", admob.run),
    ("switch", "Metica remote switch", switch.run),
    ("metica", "Metica ads", metica.run),
    ("trial", "Trial test ID", testids.run_trial),
    ("holdout", "Holdout test ID", testids.run_holdout),
    ("adjust", "Adjust revenue callbacks", adjust.run),
]
KEYS = [k for k, _, _ in STEPS]
TITLES = {k: t for k, t, _ in STEPS}


def resolve(selected: list[str] | None) -> list[str]:
    """--steps (any order, comma list) → checks to run, in run order."""
    if not selected:
        return list(KEYS)
    unknown = [s for s in selected if s not in KEYS]
    if unknown:
        raise ValueError(f"unknown check(s) {', '.join(unknown)}; checks are {', '.join(KEYS)}")
    want = set(selected)
    return [k for k in KEYS if k in want]
