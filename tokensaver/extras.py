"""Optional add-ons with Install / Uninstall, independent of any other app.

Each add-on is a list of plain commands taken from the project's own README.
Output and exit code of every command are returned to the UI, so a failing
step is shown, never swallowed. Only add-ons installed through this app are
removed by this app (tracked in extras.json); anything the user installed
themselves is reported as "installed outside" and left alone.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import config

HOME = Path.home()
CLAUDE_JSON = HOME / ".claude.json"
CLAUDE_MD = HOME / ".claude" / "CLAUDE.md"
MD_OPEN = "# >>> ai-token-saver:markitdown >>>"
MD_CLOSE = "# <<< ai-token-saver:markitdown <<<"
MD_BLOCK = (
    f"{MD_OPEN}\n## Reading Office documents (MarkItDown)\n"
    "The Read tool cannot open .docx, .doc, .pptx, .ppt, .xlsx or .xls files.\n"
    "To read one, run `markitdown <path>` via Bash and use the Markdown it prints.\n"
    f"{MD_CLOSE}\n")


@dataclass
class Extra:
    id: str
    name: str
    desc: str
    url: str
    needs: tuple = ()                       # executables that must be on PATH
    install: list = field(default_factory=list)    # list of argv lists or callables
    uninstall: list = field(default_factory=list)
    detect_mcp: str | None = None           # key in ~/.claude.json mcpServers
    detect_plugin: str | None = None        # name in `claude plugin list`
    detect_bin: str | None = None
    conflicts: str = ""


def _md_add():
    CLAUDE_MD.parent.mkdir(parents=True, exist_ok=True)
    t = CLAUDE_MD.read_text(encoding="utf-8") if CLAUDE_MD.exists() else ""
    if MD_OPEN not in t:
        CLAUDE_MD.write_text(t.rstrip("\n") + "\n" + MD_BLOCK if t else MD_BLOCK, encoding="utf-8")
    return "added MarkItDown note to ~/.claude/CLAUDE.md"


def _md_remove():
    if CLAUDE_MD.exists():
        t = CLAUDE_MD.read_text(encoding="utf-8")
        n = re.sub(re.escape(MD_OPEN) + r".*?" + re.escape(MD_CLOSE) + r"\n?", "", t, flags=re.S)
        if n != t:
            CLAUDE_MD.write_text(n, encoding="utf-8")
    return "removed MarkItDown note from ~/.claude/CLAUDE.md"


CATALOG = [
    Extra("ponytail", "Ponytail", "Plugin that nudges the agent to write the least code possible.",
          "https://github.com/DietrichGebert/ponytail", ("claude",),
          install=[["claude", "plugin", "marketplace", "add", "DietrichGebert/ponytail"],
                   ["claude", "plugin", "install", "ponytail@ponytail"]],
          uninstall=[["claude", "plugin", "uninstall", "ponytail@ponytail"],
                     ["claude", "plugin", "marketplace", "remove", "ponytail"]],
          detect_plugin="ponytail", conflicts="Overlaps with Chisle and Caveman. Use one of them."),
    Extra("chisle", "Chisle", "Keeps replies terse and code minimal, trims long command and web output. Covers Ponytail and Caveman.",
          "https://github.com/JayPokale/Chisle", ("claude", "npx"),
          install=[["npx", "-y", "chisle"]],
          uninstall=[["npx", "-y", "chisle", "--uninstall"]],
          detect_plugin="chisle"),
    Extra("serena", "Serena", "MCP server with symbol-level code tools, so the agent reads one function instead of a whole file. Adds its tool definitions to every request.",
          "https://github.com/oraios/serena", ("claude", "uv"),
          install=[["uv", "tool", "install", "-p", "3.13", "serena-agent"],
                   ["claude", "mcp", "add", "--scope", "user", "serena", "--", "serena",
                    "start-mcp-server", "--context", "claude-code", "--project-from-cwd"]],
          uninstall=[["claude", "mcp", "remove", "--scope", "user", "serena"],
                     ["uv", "tool", "uninstall", "serena-agent"]],
          detect_mcp="serena"),
    Extra("codebase-memory", "Codebase Memory", "MCP server that indexes your codebase into a knowledge graph, so structure questions are answered from the graph.",
          "https://github.com/DeusData/codebase-memory-mcp", ("npm",),
          install=[["npm", "install", "-g", "--allow-scripts=codebase-memory-mcp", "codebase-memory-mcp"],
                   ["codebase-memory-mcp", "install", "-y"]],
          uninstall=[["codebase-memory-mcp", "uninstall", "-y"],
                     ["npm", "uninstall", "-g", "codebase-memory-mcp"]],
          detect_bin="codebase-memory-mcp"),
    Extra("context7", "Context7", "MCP server that fetches current, version-specific library docs. Uses Context7's hosted server.",
          "https://github.com/upstash/context7", ("claude",),
          install=[["claude", "mcp", "add", "--scope", "user", "--transport", "http", "context7",
                    "https://mcp.context7.com/mcp"]],
          uninstall=[["claude", "mcp", "remove", "--scope", "user", "context7"]],
          detect_mcp="context7"),
    Extra("markitdown", "MarkItDown", "Converts PDF and Office documents to Markdown so they cost far fewer tokens to read.",
          "https://github.com/microsoft/markitdown", ("uv",),
          install=[["uv", "tool", "install", "markitdown[all]"], _md_add],
          uninstall=[_md_remove, ["uv", "tool", "uninstall", "markitdown"]],
          detect_bin="markitdown"),
    Extra("caveman", "Caveman", "Plugin that makes the agent reply tersely while keeping code, commands and errors exact.",
          "https://github.com/JuliusBrussee/caveman", ("claude",),
          install=[["claude", "plugin", "marketplace", "add", "JuliusBrussee/caveman"],
                   ["claude", "plugin", "install", "caveman@caveman"]],
          uninstall=[["claude", "plugin", "uninstall", "caveman@caveman"],
                     ["claude", "plugin", "marketplace", "remove", "caveman"]],
          detect_plugin="caveman", conflicts="Overlaps with Chisle. Use one of them."),
    Extra("rtk", "RTK", "Token-optimizing hook that rewrites the agent's shell commands to compact output.",
          "https://github.com/rtk-ai/rtk", ("winget", "claude"),
          install=[["winget", "install", "-e", "--id", "rtk-ai.rtk", "--accept-source-agreements", "--accept-package-agreements"],
                   ["rtk", "init", "-g"]],
          uninstall=[["rtk", "init", "-g", "--uninstall"],
                     ["winget", "uninstall", "-e", "--id", "rtk-ai.rtk"]],
          detect_bin="rtk"),
]
BY_ID = {e.id: e for e in CATALOG}


def _state_path() -> Path:
    return config.data_dir() / "extras.json"


def ours() -> set[str]:
    try:
        return set(json.loads(_state_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def _save_ours(s: set[str]) -> None:
    _state_path().write_text(json.dumps(sorted(s)), encoding="utf-8")


def _flags() -> int:
    return 0x08000000 if sys.platform == "win32" else 0     # CREATE_NO_WINDOW


def plugin_list() -> str:
    exe = shutil.which("claude")
    if not exe:
        return ""
    try:
        return subprocess.run([exe, "plugin", "list"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=40,
                              creationflags=_flags(), stdin=subprocess.DEVNULL).stdout.lower()
    except Exception:
        return ""


def present(e: Extra, plugins: str | None = None) -> bool:
    if e.detect_mcp:
        try:
            return e.detect_mcp in json.loads(CLAUDE_JSON.read_text(encoding="utf-8")).get("mcpServers", {})
        except (OSError, ValueError):
            return False
    if e.detect_plugin:
        return e.detect_plugin + "@" in (plugins if plugins is not None else plugin_list())
    if e.detect_bin:
        return shutil.which(e.detect_bin) is not None
    return False


def status(e: Extra, plugins: str | None = None) -> str:
    """not-installed | installed | outside | missing:<tool>"""
    if present(e, plugins):
        return "installed" if e.id in ours() else "outside"
    for n in e.needs:
        if not shutil.which(n):
            return f"missing:{n}"
    return "not-installed"


WINGET_OK = {-1978335189, -1978335135}    # 0x8A15002B no newer version, 0x8A150061 already installed
HINT_448 = ("\nWindows blocked a folder link (os error 448): this app was started by the installer. "
            "Close it, start AI Token Saver from the Start menu, and retry.")


def _refresh_path() -> None:
    """Pick up PATH entries added by an installer that ran after this app started."""
    if sys.platform != "win32":
        return
    import os
    import winreg
    keys = ((winreg.HKEY_CURRENT_USER, "Environment"),
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"))
    have = os.environ.get("PATH", "").split(os.pathsep)
    for root, sub in keys:
        try:
            with winreg.OpenKey(root, sub) as k:
                val = os.path.expandvars(winreg.QueryValueEx(k, "Path")[0])
        except OSError:
            continue
        have += [p for p in val.split(os.pathsep) if p and p not in have]
    os.environ["PATH"] = os.pathsep.join(have)


def _run(steps, runner=None) -> tuple[bool, str]:
    out = []
    for st in steps:
        if callable(st):
            out.append(st())
            continue
        _refresh_path()
        exe = shutil.which(st[0])
        if exe is None:
            out.append(f"$ {' '.join(st)}\n'{st[0]}' not found on PATH")
            return False, "\n".join(out)
        argv = [exe] + st[1:]
        if runner:
            code, text = runner(argv)
        else:
            r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=900, creationflags=_flags(),
                               stdin=subprocess.DEVNULL)
            code, text = r.returncode, (r.stdout or "") + (r.stderr or "")
        out.append(f"$ {' '.join(st)}\n{text.strip()[-1200:]}")
        if code != 0 and not (st[0] == "winget" and code in WINGET_OK):
            out.append(f"exit code {code}" + (HINT_448 if "os error 448" in text else ""))
            return False, "\n".join(out)
    return True, "\n".join(out)


def install(e: Extra, runner=None) -> tuple[bool, str]:
    ok, log = _run(e.install, runner)
    if ok:
        s = ours()
        s.add(e.id)
        _save_ours(s)
    return ok, log


def uninstall(e: Extra, runner=None) -> tuple[bool, str]:
    if e.id not in ours():
        return False, "Not installed by AI Token Saver. Remove it with the tool you used to install it."
    all_ok, log = True, []
    for st in e.uninstall:                      # keep going: remove as much as possible
        ok, text = _run([st], runner)
        log.append(text)
        all_ok = all_ok and ok
    if all_ok:
        s = ours()
        s.discard(e.id)
        _save_ours(s)
    return all_ok, "\n".join(log)
