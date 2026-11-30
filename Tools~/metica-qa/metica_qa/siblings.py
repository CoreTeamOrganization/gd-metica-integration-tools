"""Where the other GD tools' checkouts are. metica-qa reuses their code instead of copying it.

Looked for in this order: the config key, the environment variable, a folder of that name next to this repo,
then one in the home folder.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

REPOS = {
    # name: (config key, env var, a file that proves it is that repo, git URL)
    "gd-ad-sdk-validator": ("validator_path", "GD_AD_SDK_VALIDATOR", "devicelog.py",
                            "https://github.com/CoreTeamOrganization/gd-ad-sdk-validator"),
    "proxycatcher": ("proxycatcher_path", "PROXYCATCHER", "proxycatcher/capture.py",
                     "https://github.com/CoreTeamOrganization/proxycatcher"),
    "gd-game-probe": ("probe_path", "GD_GAME_PROBE", "src/act.js",
                      "https://github.com/CoreTeamOrganization/gd-game-probe"),
    "gd-analytics-autopilot": ("autopilot_path", "GD_ANALYTICS_AUTOPILOT", "engine/wire.py",
                               "https://github.com/CoreTeamOrganization/gd-analytics-autopilot"),
}


class Missing(RuntimeError):
    pass


def _here_root() -> Path:
    here = Path(__file__).resolve()
    # metica_qa/ → metica-qa/ → Tools~/ → repo root
    return here.parents[3] if len(here.parents) > 3 else here.parent


def candidates(name: str, explicit: Optional[str] = None) -> list[Path]:
    _key, env, _mark, _url = REPOS[name]
    out = []
    if explicit:
        out.append(Path(explicit).expanduser())
    if os.environ.get(env):
        out.append(Path(os.environ[env]).expanduser())
    out.append(_here_root().parent / name)
    out.append(Path.home() / name)
    return out


def find(name: str, explicit: Optional[str] = None) -> Optional[Path]:
    mark = REPOS[name][2]
    for c in candidates(name, explicit):
        if (c / mark).is_file():
            return c.resolve()
    return None


def require(name: str, explicit: Optional[str] = None, why: str = "") -> Path:
    found = find(name, explicit)
    if found:
        return found
    key, env, _mark, url = REPOS[name]
    tried = "\n  ".join(str(c) for c in candidates(name, explicit))
    raise Missing(f"metica-qa needs a checkout of {name}{' (' + why + ')' if why else ''}.\n"
                  f"Clone {url} next to this repo, or set {env}=/path, or `{key}:` in the game config.\n"
                  f"Looked in:\n  {tried}")


def import_path(path: Path) -> None:
    """Put a checkout first on sys.path, so its own sibling imports resolve to it."""
    p = str(path)
    if p not in sys.path:
        sys.path.insert(0, p)
