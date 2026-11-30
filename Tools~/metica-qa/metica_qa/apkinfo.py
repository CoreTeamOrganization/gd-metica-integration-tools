"""The package name and version of an .apk, read from its binary AndroidManifest.xml (no Android tools needed)."""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path

RES_STRING_POOL = 0x0001
RES_XML_START_ELEMENT = 0x0102
UTF8_FLAG = 1 << 8
TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10


class ApkError(ValueError):
    pass


def _strings(data: bytes, start: int) -> list[str]:
    _t, header, _size, count, _styles, flags, strings_start, _ = struct.unpack_from("<HHIIIIII", data, start)
    offsets = struct.unpack_from(f"<{count}I", data, start + header)
    base = start + strings_start
    out = []
    for off in offsets:
        p = base + off
        if flags & UTF8_FLAG:
            n = data[p]
            p += 2 if n & 0x80 else 1           # UTF-16 length, skipped
            n = data[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | data[p + 1]
                p += 2
            else:
                p += 1
            out.append(data[p:p + n].decode("utf-8", errors="replace"))
        else:
            n = struct.unpack_from("<H", data, p)[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
                p += 2
            out.append(data[p:p + n * 2].decode("utf-16-le", errors="replace"))
    return out


def manifest_info(axml: bytes) -> dict:
    """{package, version_name, version_code} from the manifest element."""
    pos = struct.unpack_from("<HH", axml, 0)[1] if len(axml) > 8 else 8   # skip the XML file header
    strings: list[str] = []
    while pos + 8 <= len(axml):
        ctype, header, size = struct.unpack_from("<HHI", axml, pos)
        if size < 8:
            break
        if ctype == RES_STRING_POOL:
            strings = _strings(axml, pos)
        elif ctype == RES_XML_START_ELEMENT:
            _ns, name, a_start, a_size, a_count = struct.unpack_from("<IIHHH", axml, pos + 16)
            if strings and strings[name] == "manifest":
                info = {}
                at = pos + 16 + a_start
                for i in range(a_count):
                    _ans, aname, raw, _vsize, _r0, vtype, vdata = struct.unpack_from("<IIIHBBI", axml, at + i * a_size)
                    key = strings[aname] if aname < len(strings) else ""
                    if vtype == TYPE_STRING or raw != 0xFFFFFFFF:
                        value = strings[raw if raw != 0xFFFFFFFF else vdata]
                    elif vtype == TYPE_INT_DEC:
                        value = str(vdata)
                    else:
                        value = None
                    if key in ("package", "versionName", "versionCode"):
                        info[key] = value
                return {"package": info.get("package"), "version_name": info.get("versionName"),
                        "version_code": info.get("versionCode")}
        pos += size
    raise ApkError("no manifest element in AndroidManifest.xml")


def read(apk: Path) -> dict:
    try:
        with zipfile.ZipFile(apk) as z:
            data = z.read("AndroidManifest.xml")
    except (zipfile.BadZipFile, KeyError, OSError) as e:
        raise ApkError(f"{apk} is not an APK: {e}") from e
    info = manifest_info(data)
    if not info.get("package"):
        raise ApkError(f"{apk}: no package name in the manifest")
    return info
