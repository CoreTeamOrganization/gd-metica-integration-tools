"""Drive download, proxy routing and real blocking, Adjust matching, the ad map, and the Game Probe launcher."""

import io
import json
import os
import shutil
import socket
import subprocess
import time
from datetime import datetime
from pathlib import Path

import pytest

from fake_device import PKG, FakeAdb
from metica_qa import admap, adjust_match, drive
from metica_qa import patterns as P
from metica_qa.config import Config
from metica_qa.logcat import parse_line
from metica_qa.player import Goal, ProbePlayer
from metica_qa.proxy import Proxy, ProxyError, route, unroute

# -- Drive --


class _Resp(io.BytesIO):
    def __init__(self, data, name="game.apk"):
        super().__init__(data)
        from email.message import Message
        self.headers = Message()
        self.headers["Content-Disposition"] = f'attachment; filename="{name}"'

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def test_drive_link_and_download(tmp_path):
    link = "https://drive.google.com/file/d/1Qx9aBcDeFgHiJkLmNoPqRsTuVwXyZ012/view?usp=sharing"
    assert drive.file_id(link) == "1Qx9aBcDeFgHiJkLmNoPqRsTuVwXyZ012"
    assert drive.file_id("https://drive.google.com/open?id=1Qx9aBcDeFgHiJkLmNoPqRsTuVwXyZ012")
    seen = []
    apk = drive.fetch(link, tmp_path, say=lambda m: None,
                      opener=lambda req, timeout: seen.append(req.full_url) or _Resp(b"PK\x03\x04" + b"x" * 10, "My Game.apk"))
    assert apk.name == "My_Game.apk" and apk.read_bytes().startswith(b"PK")
    assert "confirm=t" in seen[0] and "1Qx9aBcDeFgHiJkLmNoPqRsTuVwXyZ012" in seen[0]
    with pytest.raises(drive.DriveError, match="Anyone with the link"):
        drive.fetch(link, tmp_path, say=lambda m: None, opener=lambda req, timeout: _Resp(b"<!DOCTYPE html>"))
    local = tmp_path / "x.apk"
    local.write_bytes(b"PK")
    assert drive.fetch(str(local), tmp_path) == local.resolve()


# -- proxy routing (commands) and real blocking (mitmproxy) --


class _Rec:
    def __init__(self, proxy_after="127.0.0.1:9090"):
        self.cmds = []
        self.after = proxy_after

    def run(self, *a, timeout=0):
        self.cmds.append(("run",) + a)
        return subprocess.CompletedProcess(a, 0, "", "")

    def shell(self, *a, timeout=0):
        self.cmds.append(("shell",) + a)
        return self.after if a[:3] == ("settings", "get", "global") else ""


def test_route_and_unroute_commands():
    a = _Rec()
    route(a, 9090)
    unroute(a, 9090)
    assert a.cmds == [("run", "reverse", "tcp:9090", "tcp:9090"),
                      ("shell", "settings", "put", "global", "http_proxy", "127.0.0.1:9090"),
                      ("shell", "settings", "get", "global", "http_proxy"),
                      ("shell", "settings", "put", "global", "http_proxy", ":0"),
                      ("run", "reverse", "--remove", "tcp:9090")]
    with pytest.raises(ProxyError, match="did not change"):
        route(_Rec(proxy_after="null"), 9090)


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _connect(port, host):
    s = socket.create_connection(("127.0.0.1", port), timeout=10)
    s.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode())
    data = b""
    s.settimeout(10)
    try:
        while b"\r\n\r\n" not in data or len(data) < 200:
            chunk = s.recv(4096)
            if not chunk:
                break
            data += chunk
    except socket.timeout:
        pass
    s.close()
    return data.decode("latin-1")


def test_real_proxy_refuses_only_blocked_hosts():
    pytest.importorskip("mitmproxy")
    proxy = Proxy(port=_free_port(), say=lambda m: None)
    try:
        proxy.start()
    except ProxyError as e:
        pytest.skip(f"proxycatcher not available: {e}")
    try:
        # blocked: the tunnel opens, but the TLS is the proxy's own certificate, which the app refuses. A refused
        # CONNECT (502) would make Android's HttpURLConnection retry the request DIRECT, past the proxy.
        proxy.block(["firebaseremoteconfig.googleapis.com"])
        assert _tls(proxy.port, "firebaseremoteconfig.googleapis.com") == "untrusted certificate"
        end = time.time() + 5
        while proxy.refused_count("firebaseremoteconfig") < 1 and time.time() < end:
            time.sleep(0.05)
        assert proxy.refused_count("firebaseremoteconfig") == 1
        # other hosts, and the same host once unblocked, are a blind tunnel to the real server
        assert _tls(proxy.port, "app.adjust.com") != "untrusted certificate"
        proxy.block([])
        assert _tls(proxy.port, "firebaseremoteconfig.googleapis.com") != "untrusted certificate"
        assert proxy.refused_count("firebaseremoteconfig") == 1
    finally:
        proxy.stop()


def _tls(port, host):
    """CONNECT through the proxy, then a TLS handshake that checks the certificate, like a release build."""
    import ssl
    s = socket.create_connection(("127.0.0.1", port), timeout=15)
    try:
        s.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = s.recv(1)
            if not chunk:
                return "closed"
            head += chunk
        if not head.startswith(b"HTTP/1.1 200") and not head.startswith(b"HTTP/1.0 200"):
            return head.decode("latin-1").split("\r\n")[0]
        try:
            ssl.create_default_context().wrap_socket(s, server_hostname=host).close()
            return "ok"
        except ssl.SSLCertVerificationError:
            return "untrusted certificate"
        except (OSError, ssl.SSLError) as e:   # no internet here: not the proxy's certificate
            return f"other: {e}"
    finally:
        s.close()


# -- Adjust matching --


def test_created_at_and_matching():
    assert adjust_match.created_epoch("2026-11-29T15:02:44.712Z+0500") == pytest.approx(
        datetime.fromisoformat("2026-11-29T10:02:44.712+00:00").timestamp())
    ln = parse_line("11-29 15:02:44.590  25310  25310 I Monetization: [Metica] Interstitial revenue paid - AdUnit: u1, "
                    "Revenue: 0.006855222, Network: Google AdMob", 3)
    m = P.METICA_REVENUE.match(ln.tag, ln.msg)
    phone = datetime.fromisoformat("2026-11-29T15:02:44.590+05:00").timestamp()
    entries = [{"startedDateTime": "2026-11-29T10:02:45.034+00:00",
                "request": {"method": "POST", "url": "https://app.adjust.com/ad_revenue",
                            "postData": {"text": f"package_name={PKG}&revenue=0.006855&currency=USD&"
                                                 "ad_revenue_network=Google%20AdMob&created_at=2026-11-29T15:02:44.712Z%2B0500"}},
                "response": {"status": 200, "content": {"text": '{"message":"Ad revenue tracked"}'}}},
               {"startedDateTime": "2026-11-29T10:02:45.500+00:00",
                "request": {"method": "POST", "url": "https://app.adjust.com/ad_revenue",
                            "postData": {"text": "package_name=other.game&revenue=0.006855"}}, "response": {"status": 200}},
               {"startedDateTime": "2026-11-29T10:02:46.000+00:00",
                "request": {"method": "POST", "url": "https://app.adjust.com/event", "postData": {"text": "event_token=x"}},
                "response": {"status": 200}}]
    adj = adjust_match.ad_revenue(entries, PKG)
    assert len(adj) == 1 and adj[0]["revenue"] == 0.006855 and adj[0]["network"] == "Google AdMob"
    pairs, extra = adjust_match.match([(ln, m)], adj, lambda _: phone, lambda _: phone)
    assert pairs[0]["ok"] and pairs[0]["after"] == pytest.approx(0.122, abs=0.002) and not extra
    # outside the window: no pair
    pairs, extra = adjust_match.match([(ln, m)], adj, lambda _: phone + 10, lambda _: phone + 10)
    assert pairs[0]["adjust"] is None and len(extra) == 1


# -- the ad map --


def test_admap_from_applovin_lines(tmp_path, monkeypatch):
    monkeypatch.setenv("GD_TOOLS_DIR", str(tmp_path))
    lines = [parse_line(x, i) for i, x in enumerate([
        "11-29 14:31:02.100  100  100 I Unity   : [AppLovin MAX] Invoking event: OnInterstitialAdRevenuePaidEvent. "
        "Params: {adUnitId: a, placement: level_end, revenue: 0.001}",
        "11-29 14:32:10.100  100  100 I Unity   : [AppLovin MAX] Invoking event: OnRewardedAdRevenuePaidEvent. "
        "Params: {placement: booster_no_coin}",
        "11-29 14:33:00.100  100  100 I Unity   : [AppLovin MAX] Invoking event: OnInterstitialAdRevenuePaidEvent. "
        "Params: {placement: level_end}"], 1)]
    t0 = 1000.0
    ads = admap.build(lines, [(t0 - 20, "Level 3 complete, interstitial next")], lambda ln: t0 if "Interstitial" in ln.msg else None)
    by = {(a["type"], a["placement"]): a for a in ads}
    assert by[("interstitial", "level_end")]["count"] == 2
    assert by[("interstitial", "level_end")]["trigger"] == "Level 3 complete, interstitial next"
    assert by[("rewarded", "booster_no_coin")]["trigger"] is None
    admap.remember(PKG, ads, "1.0.3")
    admap.remember(PKG, [{"type": "interstitial", "placement": "level_end", "count": 1}], "1.0.4")
    mem = json.loads(admap.memory_file(PKG).read_text())
    inter = [a for a in mem["ads"] if a["k"] == "interstitial level_end"]
    assert len(inter) == 1 and inter[0]["trigger"] == "Level 3 complete, interstitial next" and inter[0]["version"] == "1.0.4"
    assert "placement booster_no_coin" in admap.prompt_block(admap.recall(PKG))


# -- the Game Probe launcher, against a stand-in Game Probe --

STANDIN = {
    "src/act.js": "// stand-in\n",
    "src/claude.js": """import fs from 'node:fs'; import path from 'node:path';
export function runAgent(prompt, opts) {
  fs.writeFileSync(process.env.TEST_OUT, JSON.stringify({ prompt, opts }));
  const dir = process.env.TEST_DIR;
  return new Promise(res => { const iv = setInterval(() => {
    const s = JSON.parse(fs.readFileSync(path.join(dir, 'session.json'), 'utf8'));
    if (s.endedAt) { clearInterval(iv); res('PLAYBOOK notes'); } }, 50); });
}
""",
    "src/phonelock.js": "export const lockPhone = () => null; export const unlockPhone = () => {}; export const lockText = l => 'busy';\n",
    "src/device.js": "export const screenSize = () => ({ w: 1080, h: 2400 });\n",
    "src/play-core.js": "export async function load(n) { return { playRules: t => `RULES-${t}` }; }\n",
    "prompts/play.md": "Role text.\n\nControl the phone ONLY with this command:\n  node src/act.js {{DIR}} shot\n\n{{PLAY_RULES}}\n"
                       "Budget: about {{MINUTES}} minutes and {{ACTIONS}} actions.\nThe command tells you what is left. When it says done, stop.\n",
}


def test_probe_launcher_end_to_end(tmp_path, monkeypatch):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    probe = tmp_path / "gd-game-probe"
    for rel, text in STANDIN.items():
        f = probe / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    (probe / "node_modules").mkdir()
    out = tmp_path / "agent.json"
    monkeypatch.setenv("TEST_OUT", str(out))
    cfg = Config.load(None, {"package": PKG, "name": "Animal Makeover ASMR", "probe_path": str(probe)})
    # a relative run folder, as `metica-qa run` gives (qa-runs\...): the launcher runs in Game Probe's folder
    monkeypatch.chdir(tmp_path)
    player = ProbePlayer(cfg, FakeAdb(), Path("run"), say=lambda m: None)
    goals = [Goal("interstitial", P.METICA_REVENUE, count=5), Goal("rewarded", P.METICA_REVENUE, count=5)]
    d = tmp_path / "run" / "play" / "trial"
    monkeypatch.setenv("TEST_DIR", str(d))
    player.start("trial", goals, admap.prompt_block([{"type": "rewarded", "placement": "booster_no_coin"}]), 2)
    end = time.time() + 20
    while not out.exists() and time.time() < end:
        time.sleep(0.05)
    assert out.exists(), (d / "player.log").read_text() if (d / "player.log").exists() else "no log"
    got = json.loads(out.read_text(encoding="utf-8"))
    prompt = got["prompt"]
    assert "- 5 × interstitial" in prompt and "- 5 × rewarded ad" in prompt
    assert "placement booster_no_coin" in prompt and "RULES-probe" in prompt
    assert f"node src/act.js {d} shot" in prompt and "about 2 minutes and 24 actions" in prompt
    assert got["opts"]["tools"] == ["Read", "Bash(node src/act.js:*)"] and got["opts"]["cwd"] == str(probe)
    s = json.loads((d / "session.json").read_text())
    assert s["pkg"] == PKG and s["device"] == "FAKE01" and s["maxSeconds"] == 120 and s["lockPid"] > 0
    assert player.running()
    player.stop(grace=10)
    assert not player.running()
    assert (d / "play-notes.txt").read_text() == "PLAYBOOK notes"
    assert json.loads((d / "session.json").read_text())["endedAt"] > 0
    assert os.path.exists(d / "goal.md")


# -- APK manifest --


def _axml(strings, attrs):
    """A minimal binary AndroidManifest.xml: string pool (UTF-16) + one <manifest> start element."""
    import struct
    data = b""
    offs = []
    for s in strings:
        offs.append(len(data))
        data += struct.pack("<H", len(s)) + s.encode("utf-16-le") + b"\0\0"
    while len(data) % 4:
        data += b"\0"
    hdr = 28
    pool_body = struct.pack(f"<{len(offs)}I", *offs) + data
    pool = struct.pack("<HHIIIIII", 0x0001, hdr, hdr + len(pool_body), len(strings), 0, 0, hdr + 4 * len(offs), 0) + pool_body
    attr_bytes = b"".join(struct.pack("<IIIHBBI", 0xFFFFFFFF, n, raw, 8, 0, t, d) for n, raw, t, d in attrs)
    ext = struct.pack("<IIHHHHHH", 0xFFFFFFFF, strings.index("manifest"), 20, 20, len(attrs), 0, 0, 0)
    elem = struct.pack("<HHIII", 0x0102, 16, 16 + len(ext) + len(attr_bytes), 1, 0xFFFFFFFF) + ext + attr_bytes
    body = pool + elem
    return struct.pack("<HHI", 0x0003, 8, 8 + len(body)) + body


def test_apk_package_from_manifest(tmp_path):
    import zipfile
    from metica_qa import apkinfo
    s = ["versionCode", "versionName", "package", "manifest", "1.0.3", PKG]
    ax = _axml(s, [(0, 0xFFFFFFFF, 0x10, 13), (1, 4, 0x03, 4), (2, 5, 0x03, 5)])
    assert apkinfo.manifest_info(ax) == {"package": PKG, "version_name": "1.0.3", "version_code": "13"}
    apk = tmp_path / "g.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("AndroidManifest.xml", ax)
    assert apkinfo.read(apk)["package"] == PKG
    with pytest.raises(apkinfo.ApkError):
        apkinfo.read(tmp_path / "missing.apk")


def _apk(tmp_path, name, manifest_strings, *, metadata=b"", dex=b"", libs=False):
    import zipfile
    s = ["versionCode", "versionName", "package", "manifest", "2.3.5", "com.ig.gun.flip.battle", *manifest_strings]
    ax = _axml(s, [(0, 0xFFFFFFFF, 0x10, 28), (1, 4, 0x03, 4), (2, 5, 0x03, 5)])
    apk = tmp_path / name
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("AndroidManifest.xml", ax)
        z.writestr("classes.dex", dex)
        if metadata:
            z.writestr("assets/bin/Data/Managed/Metadata/global-metadata.dat", metadata)
        if libs:
            z.writestr("lib/arm64-v8a/libil2cpp.so", b"\x7fELF")
    return apk


def test_scan_play_split_base_with_pairip(tmp_path):
    from metica_qa import apkinfo
    meta = b"Initializing GDMonetization v5.4.0[SDK] Session Count : [SDK] Using  as main AdNetwork revenue paid"
    apk = _apk(tmp_path, "play.apk", ["requiredSplitTypes", "com.android.vending.derived.apk.id"],
               metadata=meta, dex=b"..Lcom/pairip/licensecheck/LicenseClient;..")
    s = apkinfo.scan(apk)
    assert s["split_base"] and s["play_derived"] and s["pairip"] and s["gdsdk"] == "5.4.0"
    assert s["literals"]["main"] and s["literals"]["remote_saved"] is False
    errors, warnings = apkinfo.problems(s)
    assert "base part of a Google Play install" in errors[0]
    assert any("PairIP" in w for w in warnings) and any("'Remote Switch saved'" in w for w in warnings)
    ok = apkinfo.scan(_apk(tmp_path, "ci.apk", [], metadata=meta + b"Remote Switch saved", libs=True))
    assert not ok["split_base"] and not ok["pairip"] and apkinfo.problems(ok)[0] == []
