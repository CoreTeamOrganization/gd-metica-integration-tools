"""The QA steps, in the order they run."""

from __future__ import annotations

from metica_qa.steps import adjust, admob, applovin, fivebyfive, fresh, metica, remote

STEPS = [
    ("fresh", "Fresh start", fresh.run),
    ("admob", "AdMob ads", admob.run),
    ("applovin", "AppLovin ads", applovin.run),
    ("remote", "Remote switch", remote.run),
    ("metica", "Metica ads", metica.run),
    ("5x5", "5x5 test (Trial + Holdout)", fivebyfive.run),
    ("adjust", "Adjust callbacks", adjust.run),
]
KEYS = [k for k, _, _ in STEPS]
TITLES = {k: t for k, t, _ in STEPS}

# Steps that read the first, fresh session; "fresh" runs before them on its own.
NEEDS_FRESH = {"admob", "applovin", "remote"}


def resolve(selected: list[str] | None) -> list[str]:
    """--steps (any order, comma list) → steps to run, in run order."""
    if not selected:
        return list(KEYS)
    unknown = [s for s in selected if s not in KEYS]
    if unknown:
        raise ValueError(f"unknown step(s) {', '.join(unknown)}; steps are {', '.join(KEYS)}")
    want = set(selected)
    if want & NEEDS_FRESH:
        want.add("fresh")
    return [k for k in KEYS if k in want]
