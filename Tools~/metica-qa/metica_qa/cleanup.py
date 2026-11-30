"""Undo device changes however the run ends: normal end, error, Ctrl-C, kill.

    with Cleanup() as cleanup:
        adb.setprop(prop, "metica-force-test")
        cleanup.add("reset test user id", lambda: adb.setprop(prop, ""))

Actions run last-added first, each at most once, and one failing does not stop
the rest. Build step 3 registers `settings put global http_proxy :0` here.
"""

from __future__ import annotations

import atexit
import signal
import threading
from typing import Callable


class Cleanup:
    def __init__(self, say: Callable[[str], None] = print):
        self._items: list[tuple[str, Callable[[], None]]] = []
        self._lock = threading.Lock()
        self._say = say
        self._old: dict[int, object] = {}
        self.ran: list[tuple[str, str]] = []      # (name, "ok" | error)

    def add(self, name: str, fn: Callable[[], None]) -> None:
        with self._lock:
            self._items.append((name, fn))

    def run(self) -> None:
        while True:
            with self._lock:
                if not self._items:
                    return
                name, fn = self._items.pop()
            try:
                fn()
                self.ran.append((name, "ok"))
            except BaseException as e:  # noqa: BLE001 — every action gets its turn
                self.ran.append((name, f"{type(e).__name__}: {e}"))
                self._say(f"  cleanup '{name}' failed: {e}")

    def _on_signal(self, signum, _frame) -> None:
        # turn the signal into an exception so `with` blocks and finally clauses run
        if signum == signal.SIGINT:
            raise KeyboardInterrupt
        raise SystemExit(128 + signum)

    def __enter__(self) -> "Cleanup":
        atexit.register(self.run)
        if threading.current_thread() is threading.main_thread():
            # SIGBREAK: Windows' Ctrl+Break, which the web UI sends to stop a run
            sigs = [signal.SIGINT, signal.SIGTERM] + [getattr(signal, n) for n in ("SIGHUP", "SIGBREAK") if hasattr(signal, n)]
            for s in sigs:
                try:
                    self._old[s] = signal.signal(s, self._on_signal)
                except (ValueError, OSError):
                    pass
        return self

    def __exit__(self, *_exc) -> None:
        try:
            self.run()
        finally:
            for s, old in self._old.items():
                try:
                    signal.signal(s, old)
                except (ValueError, OSError, TypeError):
                    pass
            try:
                atexit.unregister(self.run)
            except Exception:  # noqa: BLE001
                pass
