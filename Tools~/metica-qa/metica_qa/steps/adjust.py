"""7. Adjust callbacks: Metica revenue lines matched to Adjust ad_revenue events.

Comes in build step 3 (GD Analytics Validator CLI, proxy on :9090, matching,
red boxes). The proxy reset `settings put global http_proxy :0` will be
registered with the run's Cleanup so it runs even when the run fails.
"""

from metica_qa.steps.base import Context, StepRun


def run(ctx: Context, r: StepRun) -> None:
    r.skip("Comes in build step 3 (GD Analytics Validator CLI + Adjust matching).")
