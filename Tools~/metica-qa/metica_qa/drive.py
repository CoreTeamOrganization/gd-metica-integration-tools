"""Get the build: a Google Drive link (shared as "Anyone with the link") or a local .apk path."""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Callable, Optional

_ID = re.compile(r"(?:/file/d/|/d/|[?&]id=)([\w-]{20,})")
CHUNK = 1 << 20
PK = b"PK"   # an APK is a zip


class DriveError(RuntimeError):
    pass


def file_id(link: str) -> Optional[str]:
    m = _ID.search(link or "")
    return m.group(1) if m else None


def is_drive(link: str) -> bool:
    return bool(link) and ("drive.google.com" in link or "drive.usercontent.google.com" in link)


def download_url(fid: str) -> str:
    # confirm=t skips the "can't scan this large file for viruses" page
    return f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t"


def _filename(headers: Message, fid: str) -> str:
    name = headers.get_filename() if hasattr(headers, "get_filename") else None
    name = re.sub(r"[^\w.\-]+", "_", name or "") or f"{fid}.apk"
    return name if name.lower().endswith(".apk") else name + ".apk"


def fetch(link: str, dest: Path, say: Callable[[str], None] = print,
          opener: Optional[Callable] = None) -> Path:
    """The local .apk for `link`. A local path is returned as is; a Drive link is downloaded into `dest`."""
    p = Path(link).expanduser()
    if not is_drive(link):
        if p.is_file():
            return p.resolve()
        raise DriveError(f"Not a Google Drive link and no such file: {link}")
    fid = file_id(link)
    if not fid:
        raise DriveError(f"Could not find the file id in the Drive link: {link}")
    dest.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(download_url(fid), headers={"User-Agent": "metica-qa"})
    try:
        resp = (opener or urllib.request.urlopen)(req, timeout=60)
    except urllib.error.HTTPError as e:
        raise DriveError(f"Google Drive answered {e.code}. Share the file as \"Anyone with the link\".") from None
    except (urllib.error.URLError, OSError) as e:
        raise DriveError(f"Could not reach Google Drive: {getattr(e, 'reason', e)}") from None
    with resp:
        first = resp.read(CHUNK)
        if not first.startswith(PK):
            raise DriveError("Google Drive sent a web page, not the APK. Share the file as \"Anyone with the link\" "
                             "(Share > General access).")
        out = dest / _filename(resp.headers, fid)
        part = out.with_suffix(out.suffix + ".part")
        total = len(first)
        with open(part, "wb") as f:
            f.write(first)
            while True:
                chunk = resp.read(CHUNK)
                if not chunk:
                    break
                f.write(chunk)
                total += len(chunk)
        part.replace(out)
    say(f"  downloaded {out.name} ({total / 1e6:.0f} MB)")
    return out
