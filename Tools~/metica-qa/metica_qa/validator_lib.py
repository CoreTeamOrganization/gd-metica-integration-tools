"""Reuse gd-ad-sdk-validator's device helpers instead of copying them.

`devicelog.py` there already handles the hard parts: the app's live process ids
(which change on every relaunch), relaunching through the launcher intent, a
clean relaunch with `pm clear`, and crash detection. It is stdlib-only, so it
is imported straight from a checkout, the same way that tool takes proxycatcher
from a sibling folder.

Where the checkout is looked for, in order: `validator_path` in the config,
$GD_AD_SDK_VALIDATOR, a `gd-ad-sdk-validator` folder next to this repo, then
~/gd-ad-sdk-validator.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Iterator, Optional

ENV = "GD_AD_SDK_VALIDATOR"
NEEDED = ("app_pids", "relaunch", "relaunch_clean", "crashed", "measure_clock_offset")

_module: Optional[ModuleType] = None


class ValidatorMissing(RuntimeError):
    pass


def _candidates(explicit: Optional[str]) -> Iterator[Path]:
    if explicit:
        yield Path(explicit).expanduser()
    if os.environ.get(ENV):
        yield Path(os.environ[ENV]).expanduser()
    here = Path(__file__).resolve()
    if len(here.parents) > 3:
        # metica_qa/ → metica-qa/ → Tools~/ → repo root
        yield here.parents[3].parent / "gd-ad-sdk-validator"
    yield Path.home() / "gd-ad-sdk-validator"


def devicelog(explicit: Optional[str] = None) -> ModuleType:
    """gd-ad-sdk-validator's devicelog module, or a clear error."""
    global _module
    if _module is not None:
        return _module
    tried = []
    for folder in _candidates(explicit):
        tried.append(str(folder))
        if not (folder / "devicelog.py").is_file():
            continue
        if str(folder) not in sys.path:
            # first, so its own sibling imports (classify, model) resolve to it
            sys.path.insert(0, str(folder))
        mod = importlib.import_module("devicelog")
        missing = [n for n in NEEDED if not hasattr(mod, n)]
        if missing:
            raise ValidatorMissing(
                f"{folder}/devicelog.py has no {', '.join(missing)}. Update that checkout "
                "(git pull) — metica-qa uses those functions.")
        _module = mod
        return mod
    raise ValidatorMissing(
        "metica-qa reuses devicelog.py from the gd-ad-sdk-validator repo, and found no checkout.\n"
        "Clone https://github.com/CoreTeamOrganization/gd-ad-sdk-validator next to this repo, or set "
        f"{ENV}=/path/to/it, or `validator_path:` in the game config.\nLooked in:\n  " + "\n  ".join(tried))
