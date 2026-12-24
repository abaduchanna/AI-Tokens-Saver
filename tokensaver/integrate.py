"""Connect / disconnect Claude Code and Codex, and clean up leftovers of
other tools (Headroom) that the user no longer has.

Every file edit makes a timestamped ``.ats-backup-*`` copy first. Entries of
this app are recognisable (``ANTHROPIC_BASE_URL`` pointing at our port, a
SessionStart hook ending in ``--guard``, marker blocks ``ai-token-saver``), so
disconnect removes exactly what connect added.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
from pathlib import Path

HOME = Path.home()
CLAUDE_SETTINGS = HOME / ".claude" / "settings.json"
CLAUDE_JSON = HOME / ".claude.json"
STATUSLINE = HOME / ".claude" / "hooks" / "ai-token-saver-statusline.sh"
CODEX_CONFIG = HOME / ".codex" / "config.toml"
MARK_OPEN = "# >>> ai-token-saver:codex >>>"
MARK_CLOSE = "# <<< ai-token-saver:codex <<<"
FOREIGN_BLOCK = re.compile(r"^# >>> headroom:[\w.-]+ >>>.*?^# <<< headroom:[\w.-]+ <<<[ \t]*\n?", re.S | re.M)


def guard_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --guard'
    return f'"{sys.executable}" -m tokensaver --guard'


def _backup(p: Path) -> None:
    if p.exists():
        shutil.copy2(p, p.with_name(f"{p.name}.ats-backup-{time.strftime('%Y%m%d%H%M%S')}"))


def _read_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _write_json(p: Path, obj: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and _read_json(p) == obj:
        return                                   # nothing changed: leave the user's file alone
    _backup(p)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _is_our_hook(cmd: str) -> bool:
    return cmd.rstrip().endswith("--guard") and "tokensaver" in cmd.lower()


def base_url(port: int) -> str:
    return f"http://127.0.0.1:{port}"


# ---------------------------------------------------------------- Claude Code status line

# Only a session that really goes through the running proxy gets the label, so
# the script checks its own environment and asks the proxy, not the settings.
STATUSLINE_SH = r"""#!/bin/bash
# AI Token Saver status line (managed by AI Token Saver).
IFS= read -r -d '' _
case "$ANTHROPIC_BASE_URL" in http://127.0.0.1:*) ;; *) exit 0 ;; esac
health=$(curl -s -m 1 --noproxy '*' "$ANTHROPIC_BASE_URL/__ats/health" 2>/dev/null)
case "$health" in
  *'"enabled": true'*)  printf '\033[32mai token saver mode on\033[0m\n' ;;
  *'"enabled": false'*) printf '\033[33mai token saver mode paused\033[0m\n' ;;
esac
exit 0
"""


def _is_our_statusline(entry) -> bool:
    return isinstance(entry, dict) and STATUSLINE.name in str(entry.get("command", ""))


def _add_statusline(s: dict) -> None:
    """Put our status line into settings ``s``; another tool's line is left alone."""
    if s.get("statusLine") and not _is_our_statusline(s["statusLine"]):
        return
    STATUSLINE.parent.mkdir(parents=True, exist_ok=True)
    STATUSLINE.write_bytes(STATUSLINE_SH.encode("utf-8"))       # bytes: bash needs LF
    # Sourced and without refreshInterval: fewer processes per render on Windows.
    s["statusLine"] = {"type": "command", "command": f'source "{STATUSLINE.as_posix()}"'}


def ensure_statusline() -> None:
    """Add the status line for users who connected before it existed.

    The script file marks that it was added once, so a user who then removes
    the entry from settings.json does not get it back at every session start.
    """
    if STATUSLINE.exists():
        if STATUSLINE.read_bytes() != STATUSLINE_SH.encode("utf-8"):
            STATUSLINE.write_bytes(STATUSLINE_SH.encode("utf-8"))
        return
    s = _read_json(CLAUDE_SETTINGS)
    _add_statusline(s)
    _write_json(CLAUDE_SETTINGS, s)


# ---------------------------------------------------------------- Claude Code

def claude_connected(port: int) -> bool:
    return _read_json(CLAUDE_SETTINGS).get("env", {}).get("ANTHROPIC_BASE_URL") == base_url(port)


def connect_claude(port: int) -> None:
    s = _read_json(CLAUDE_SETTINGS)
    env = s.setdefault("env", {})
    env["ANTHROPIC_BASE_URL"] = base_url(port)
    groups = s.setdefault("hooks", {}).setdefault("SessionStart", [])
    for g in groups:
        g["hooks"] = [h for h in g.get("hooks", []) if not _is_our_hook(h.get("command", ""))]
    groups[:] = [g for g in groups if g.get("hooks")]
    groups.append({"matcher": "startup|resume|clear|compact",
                   "hooks": [{"type": "command", "command": guard_command(), "timeout": 8}]})
    _add_statusline(s)
    _write_json(CLAUDE_SETTINGS, s)


def disconnect_claude(port: int) -> None:
    s = _read_json(CLAUDE_SETTINGS)
    if not s:
        return
    env = s.get("env", {})
    if str(env.get("ANTHROPIC_BASE_URL", "")).startswith("http://127.0.0.1:") and \
            env.get("ANTHROPIC_BASE_URL") == base_url(port):
        env.pop("ANTHROPIC_BASE_URL")
    groups = s.get("hooks", {}).get("SessionStart", [])
    for g in groups:
        g["hooks"] = [h for h in g.get("hooks", []) if not _is_our_hook(h.get("command", ""))]
    if "hooks" in s:
        s["hooks"]["SessionStart"] = [g for g in groups if g.get("hooks")]
        if not s["hooks"]["SessionStart"]:
            s["hooks"].pop("SessionStart")
    if _is_our_statusline(s.get("statusLine")):
        s.pop("statusLine")
    _write_json(CLAUDE_SETTINGS, s)
    STATUSLINE.unlink(missing_ok=True)


# ---------------------------------------------------------------- Codex

def codex_connected(port: int) -> bool:
    try:
        return MARK_OPEN in CODEX_CONFIG.read_text(encoding="utf-8")
    except OSError:
        return False


def connect_codex(port: int) -> str | None:
    """Returns an error string if the config cannot be changed safely."""
    text = CODEX_CONFIG.read_text(encoding="utf-8") if CODEX_CONFIG.exists() else ""
    if MARK_OPEN in text:
        text = re.sub(re.escape(MARK_OPEN) + r".*?" + re.escape(MARK_CLOSE) + r"\n?", "", text, flags=re.S)
    if re.search(r"^openai_base_url\s*=", text, re.M):
        return "config.toml already sets openai_base_url (another tool?). Remove it first."
    block = f'{MARK_OPEN}\nopenai_base_url = "{base_url(port)}/v1"\n{MARK_CLOSE}\n'
    CODEX_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    _backup(CODEX_CONFIG)
    CODEX_CONFIG.write_text(block + text, encoding="utf-8")
    return None


def disconnect_codex() -> None:
    if not CODEX_CONFIG.exists():
        return
    text = CODEX_CONFIG.read_text(encoding="utf-8")
    new = re.sub(re.escape(MARK_OPEN) + r".*?" + re.escape(MARK_CLOSE) + r"\n?", "", text, flags=re.S)
    if new != text:
        _backup(CODEX_CONFIG)
        CODEX_CONFIG.write_text(new, encoding="utf-8")


# ---------------------------------------------------------------- foreign leftovers

TEXT_FILES = [HOME / ".bashrc", HOME / ".bash_profile", HOME / ".zshrc", HOME / ".profile",
              HOME / ".claude" / "CLAUDE.md", HOME / ".codex" / "AGENTS.md", CODEX_CONFIG]


def _toml_headroom_tables(text: str) -> str:
    out, skip = [], False
    for ln in text.split("\n"):
        st = ln.strip()
        if st.startswith("["):
            skip = bool(re.match(r"\[+mcp_servers\.headroom", st))
        if st.startswith("# --- Headroom"):
            continue
        if not skip:
            out.append(ln)
    return "\n".join(out)


def find_headroom() -> list[str]:
    """Human-readable list of Headroom entries still wired into this machine."""
    found = []
    for p in TEXT_FILES:
        try:
            t = p.read_text(encoding="utf-8")
        except OSError:
            continue
        if FOREIGN_BLOCK.search(t) or (p == CODEX_CONFIG and "mcp_servers.headroom" in t):
            found.append(str(p))
    s = _read_json(CLAUDE_SETTINGS)
    if "headroom" in json.dumps(s.get("hooks", {})).lower() or "headroom" in json.dumps(s.get("statusLine", {})).lower() \
            or ":6767" in str(s.get("env", {}).get("ANTHROPIC_BASE_URL", "")):
        found.append(str(CLAUDE_SETTINGS))
    if "headroom" in _read_json(CLAUDE_JSON).get("mcpServers", {}):
        found.append(str(CLAUDE_JSON))
    codex_hooks = HOME / ".codex" / "hooks.json"
    try:
        if "headroom" in codex_hooks.read_text(encoding="utf-8").lower():
            found.append(str(codex_hooks))
    except OSError:
        pass
    return found


def clean_headroom() -> list[str]:
    """Remove those entries (backups made). Returns files changed."""
    changed = []
    for p in TEXT_FILES:
        try:
            t = p.read_text(encoding="utf-8")
        except OSError:
            continue
        new = FOREIGN_BLOCK.sub("", t)
        if p == CODEX_CONFIG:
            new = _toml_headroom_tables(new)
        if new != t:
            _backup(p)
            p.write_text(new, encoding="utf-8")
            changed.append(str(p))
    s = _read_json(CLAUDE_SETTINGS)
    dirty = False
    if "headroom" in json.dumps(s.get("statusLine", {})).lower():
        s.pop("statusLine")
        dirty = True
    if ":6767" in str(s.get("env", {}).get("ANTHROPIC_BASE_URL", "")):
        s["env"].pop("ANTHROPIC_BASE_URL")
        dirty = True
    for ev, groups in list(s.get("hooks", {}).items()):
        for g in groups:
            before = len(g.get("hooks", []))
            g["hooks"] = [h for h in g.get("hooks", []) if "headroom" not in h.get("command", "").lower()]
            dirty = dirty or len(g["hooks"]) != before
        s["hooks"][ev] = [g for g in groups if g.get("hooks")]
    if dirty:
        _write_json(CLAUDE_SETTINGS, s)
        changed.append(str(CLAUDE_SETTINGS))
    cj = _read_json(CLAUDE_JSON)
    if "headroom" in cj.get("mcpServers", {}):
        cj["mcpServers"].pop("headroom")
        _write_json(CLAUDE_JSON, cj)
        changed.append(str(CLAUDE_JSON))
    hooks = HOME / ".codex" / "hooks.json"
    try:
        hj = json.loads(hooks.read_text(encoding="utf-8"))
        hs = json.dumps(hj)
        if "headroom" in hs.lower():
            def prune(o):
                if isinstance(o, list):
                    return [prune(x) for x in o if "headroom" not in json.dumps(x).lower() or isinstance(x, (list, dict)) and prune(x)]
                if isinstance(o, dict):
                    return {k: prune(v) for k, v in o.items()}
                return o
            new = prune(hj)
            if json.dumps(new) != hs:
                _write_json(hooks, new)
                changed.append(str(hooks))
    except (OSError, ValueError):
        pass
    return changed
