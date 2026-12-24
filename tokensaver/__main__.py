"""Entry point.

  AITokenSaver.exe            tray app (starts the proxy if it is not running)
  AITokenSaver.exe --serve    headless proxy only
  AITokenSaver.exe --guard    SessionStart hook: make sure the proxy is up
  AITokenSaver.exe --selftest check engine and exit 0/1
  AITokenSaver.exe --uninstall undo config changes (used by the uninstaller)
"""
from __future__ import annotations

import os
import sys
import time

from . import config, integrate, proxy


def _banner(port: int, rebound: bool = False) -> None:
    """SessionStart hook output: JSON systemMessage is shown to the user in the CLI."""
    import json
    d = proxy.stats(port) or {}
    b, a = d.get("tokens_before", 0), d.get("tokens_after", 0)
    if not d.get("enabled", True):
        msg = "AI Token Saver: PAUSED"
    else:
        msg = f"AI Token Saver: ON (port {port})"
        if b:
            msg += f" - saved {100 * max(0, b - a) // b}% of {b:,} tokens this run"
    if rebound:
        msg += " | Claude Code was not bound; re-bound now, restart Claude Code once to apply"
    print(json.dumps({"systemMessage": msg}))


def guard() -> int:
    port = config.load_settings()["port"]
    if not proxy.running(port):
        proxy.spawn_serve()
        for _ in range(40):
            time.sleep(0.1)
            if proxy.running(port):
                break
        else:
            print("AI Token Saver proxy could not be started", file=sys.stderr)
            return 0                    # never block the session
    rebound = False
    try:                                # force-bind: heal a lost ANTHROPIC_BASE_URL
        if not integrate.claude_connected(port):
            integrate.connect_claude(port)
            rebound = True
        integrate.ensure_statusline()
    except Exception:
        pass
    _banner(port, rebound)
    return 0


def serve() -> int:
    port = config.load_settings()["port"]
    if proxy.running(port):
        return 0
    try:
        srv = proxy.Server(port)
    except OSError as exc:
        print(f"cannot bind port {port}: {exc}", file=sys.stderr)
        return 1
    srv.serve_forever()
    return 0


def selftest() -> int:
    from . import engine
    log = "\n".join(f"Compiling x{i} v1.{i}" for i in range(500)) + "\nerror: boom"
    out, _ = engine.compress_text(log, "Bash")
    ok = len(out) < len(log) // 3 and "error: boom" in out
    print("engine", "ok" if ok else "FAIL")
    return 0 if ok else 1


def uninstall() -> int:
    """Run by the uninstaller: undo every config change, stop the proxy."""
    from . import app, extras, integrate
    port = config.load_settings()["port"]
    for fn in (lambda: integrate.disconnect_claude(port), integrate.disconnect_codex,
               lambda: app.set_autostart(False), lambda: proxy.stop(port)):
        try:
            fn()
        except Exception:
            pass
    for eid in sorted(extras.ours()):          # only what this app installed
        try:
            extras.uninstall(extras.BY_ID[eid])
        except Exception:
            pass
    return 0


def main() -> int:
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--uninstall":
        return uninstall()
    if arg == "--guard":
        return guard()
    if arg == "--serve":
        return serve()
    if arg == "--selftest":
        return selftest()
    from .app import run
    return run(hidden="--hidden" in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
