"""The phone's traffic through a proxy on this computer, over the USB cable, to block hosts for a while.

    proxy = Proxy(port=9090).start()
    proxy.route(adb)                                       # adb reverse + global http_proxy 127.0.0.1:9090
    proxy.block(["firebaseremoteconfig.googleapis.com"])   # refused from now on, live
    proxy.block([])                                        # everything through again
    proxy.unroute(adb)                                     # http_proxy :0, reverse --remove

Blocking: the proxy takes a blocked host's TLS with its own certificate, which a release build does not trust. The
app sees a certificate error, so the game is not patched and Wi-Fi stays on.
Why not proxycatcher's set_blocked(hosts, "refuse") (a 502 to the CONNECT): Android's HttpURLConnection (the
OkHttp inside it) treats a failed proxy as a failed route and retries the same request DIRECT, past the proxy.
Seen on com.ig.gun.flip.battle: 2 refused CONNECTs, then the Remote Config fetch succeeded. A certificate error
is not retried on another route. If a build does trust the proxy's CA, set_blocked(.., "503") still fails the
decrypted request. The runner registers unroute with Cleanup, so the phone never keeps pointing at a proxy that
has gone.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from metica_qa import siblings


class ProxyError(RuntimeError):
    pass


def _matches(host: str, blocked: str) -> bool:
    host, blocked = host.lower().rstrip("."), blocked.lower().rstrip(".")
    return host == blocked or host.endswith("." + blocked)


def _capture_class(explicit: Optional[str] = None):
    try:
        from proxycatcher import Capture  # pip install -e ../proxycatcher
        return Capture
    except ImportError:
        pass
    path = siblings.find("proxycatcher", explicit)
    if path is None:
        raise ProxyError("proxycatcher is not installed: pip install -e ../proxycatcher (or clone it next to this repo)")
    siblings.import_path(path)
    try:
        from proxycatcher import Capture
    except ImportError as e:
        raise ProxyError(f"proxycatcher could not load ({e}). Its proxy needs mitmproxy: pip install 'mitmproxy>=12'") from e
    return Capture


def route(adb, port: int) -> None:
    r = adb.run("reverse", f"tcp:{port}", f"tcp:{port}", timeout=20)
    if r.returncode != 0:
        raise ProxyError(f"adb reverse failed: {(r.stderr or r.stdout).strip()}")
    adb.shell("settings", "put", "global", "http_proxy", f"127.0.0.1:{port}")
    now = adb.shell("settings", "get", "global", "http_proxy")
    if now != f"127.0.0.1:{port}":
        raise ProxyError(f"The phone's proxy setting did not change (it says {now!r}).")


def unroute(adb, port: int) -> None:
    adb.shell("settings", "put", "global", "http_proxy", ":0")
    adb.run("reverse", "--remove", f"tcp:{port}", timeout=20)


class Proxy:
    def __init__(self, port: int = 9090, say: Callable[[str], None] = print, explicit_path: Optional[str] = None):
        self.port = port
        self.say = say
        self._path = explicit_path
        self.cap = None
        self.routed = None          # the Adb the phone is routed through, or None
        self.blocked: list[str] = []
        self.refused: dict[str, int] = {}
        self._lock = threading.Lock()

    def _on_event(self, kind: str, payload: dict) -> None:
        if kind in ("blocked", "tls_refused"):
            host = payload.get("host", "")
            if kind == "tls_refused" and not any(_matches(host, b) for b in self.blocked):
                return
            with self._lock:
                self.refused[host] = self.refused.get(host, 0) + 1

    def start(self) -> "Proxy":
        if self.cap is not None:
            return self
        Capture = _capture_class(self._path)
        # domains=None: decrypt nothing, only see host names and refuse the blocked ones
        self.cap = Capture(domains=None, port=self.port, on_event=self._on_event)
        try:
            self.cap.start()
        except Exception as e:  # noqa: BLE001 — CaptureError carries a plain message
            self.cap = None
            raise ProxyError(f"The proxy could not start on port {self.port}: {e}") from e
        return self

    def block(self, hosts: list[str]) -> None:
        if self.cap is None:
            raise ProxyError("The proxy is not running.")
        self.blocked = list(hosts)
        # decrypt only the blocked hosts: the app refuses the proxy's certificate (no direct retry)
        col = getattr(self.cap, "_collector", None)
        if col is not None:
            col.domains = [h.lower().strip() for h in self.blocked]
        self.cap.domains = list(self.blocked)
        self.cap.set_blocked(self.blocked, "503")

    def route(self, adb) -> None:
        route(adb, self.port)
        self.routed = adb

    def unroute(self) -> None:
        if self.routed is not None:
            adb, self.routed = self.routed, None
            unroute(adb, self.port)

    def refused_count(self, host_part: str) -> int:
        with self._lock:
            return sum(n for h, n in self.refused.items() if host_part in h)

    def seen(self) -> dict:
        return dict(self.cap.seen_hosts) if self.cap is not None else {}

    def stop(self) -> None:
        self.unroute()
        if self.cap is not None:
            try:
                self.cap.stop()
            finally:
                self.cap = None
