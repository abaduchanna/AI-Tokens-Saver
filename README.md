# AI Token Saver

Tray app that shrinks what Claude Code (and Codex in API-key mode) sends to the
model. It is a local proxy with its **own compression engine**. It does not
install, call or depend on Headroom or any other tool, so removing those tools
cannot stop it.

## How it works

```
Claude Code  ->  http://127.0.0.1:47821  ->  api.anthropic.com
                  (compress request body, stream response back untouched)
```

* The proxy is pure Python standard library, packaged with PyInstaller. No pip
  install at runtime, no venv, nothing downloaded.
* It runs as its own background process. Closing or crashing the window never
  cuts off a coding session.
* A `SessionStart` hook (`AITokenSaver.exe --guard`) restarts the proxy if it
  is not running, so a crash cannot leave Claude Code pointing at a dead port.
* While a terminal Claude Code session runs through the proxy, its status line
  (lower left) shows `ai token saver mode on`, or `paused`. An existing status
  line from another tool is never replaced.
* It fails open: if the engine throws, the original request is forwarded as is.
  Auth headers (API key or OAuth), `anthropic-beta` and streaming pass through.
* Uninstall runs `--uninstall`, which removes the `ANTHROPIC_BASE_URL` entry,
  the hook, the Codex block and the autostart entry. Config files are backed up
  as `*.ats-backup-<timestamp>` before every edit.

## What the engine does

Per tool output (stateless, deterministic, so prompt caches stay valid):
ANSI and progress-bar cleanup, run/template collapsing, error-aware log
selection (keeps errors, head and tail), JSON minify and array sampling, grep
results grouped per file, path lists grouped per directory.

Per conversation: tool results older than a window are shortened; a `Read` of a
file that was read or edited again later is replaced by a one-line stub. The
window edge moves in steps of `quantum` results, not every turn, so a cached
prefix is rewritten once per step.

Never touched: system prompt, tool definitions, user text, assistant text,
thinking blocks, error results, and the content of recent `Read` results (an
`Edit` must still match the file exactly).

## Extras (install / uninstall inside the app)

Ponytail, Chisle, Serena, Codebase Memory, Context7, MarkItDown, Caveman, RTK.
Each runs the install commands from the project's own README; output and exit
code are shown in the app. Only add-ons installed through this app are removed
by it (and by the uninstaller); anything you installed yourself is shown as
"Installed by you" and left alone. Chisle covers Ponytail and Caveman, so use
one of them. Verified end to end: Context7 (install, detect, uninstall). The
other seven use the documented commands but were not run here: Serena's MCP
flags, Codebase Memory's `install -y` / `uninstall -y` and RTK's
`init -g --uninstall` are the least certain.

## Measured savings

`bench/run_bench.py` replays synthetic 20-turn agent sessions built from real
command output of three local repos (`bench/make_corpus.py`; 122 outputs, 2.0 MB:
file reads, git log/diff, grep, find, pytest, pip, npm, JSON). Metric: sum over
every turn of the input tokens of that turn's request (tiktoken `cl100k_base`,
same counter for every engine), before prompt-cache discounts.

| Level | Conversation content | Whole request incl. 21.8k-token Claude Code prefix |
|-------|---------------------:|---------------------------------------------------:|
| Safe (keep 8 newest results) | 63.3% | 43.1% |
| Balanced (keep 6) | 69.7% | 47.5% |
| **Max (keep 4, default)** | **78.0%** | **53.1%** |

Read this carefully:

* The 75% target is met on **conversation content** at Max. It is **not** met
  on the whole request, because the system prompt and tool schemas
  (~21.8k tokens, measured on a real request) are never touched.
* Real Claude Code already caps large tool outputs itself, so short sessions
  save little (a live 6-request session saved 0 to 1.5%). Savings come from
  long sessions, where old tool results pile up.
* Billing is not the same as tokens sent. Claude Code reads most of its prefix
  from the prompt cache at a discount, and shortening old results rewrites part
  of that cache. The proxy records `cache_read` / `cache_creation` usage per
  request in `stats.jsonl` so you can judge the real effect on your own bill.
* Headroom 0.45.0 through its public `compress()` API saved 1.1% on the same
  benchmark (default and `coding` profile). That is not a fair head-to-head: the
  desktop app configures its own proxy with settings that call does not use.

Reproduce: `python bench/make_corpus.py bench/corpus.jsonl <repo> ...`, then
`python bench/presets.py`.

## Build

```powershell
python -m pip install PySide6 pyinstaller
powershell -ExecutionPolicy Bypass -File build.ps1     # -> installer\AITokenSaver_Setup.exe
python tests\run_all.py                                 # unit + proxy + config + GUI tests
```

Needs Inno Setup 6 (`winget install JRSoftware.InnoSetup`). Builds are unsigned.

## Settings and data

`%LOCALAPPDATA%\AITokenSaver\` holds `settings.json`, `stats.jsonl` and
`error.log`. Port `47821` (Headroom used 6767, so both can coexist). Levels,
autostart and the `$` estimate price are in the Settings page.
