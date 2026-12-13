"""Build a benchmark corpus of realistic coding-agent tool outputs.

Everything is produced by running ordinary commands over public/own source
trees (no private transcripts). Output: corpus.jsonl, one object per line:
{"tool": "Bash|Read|Grep|Glob", "cmd": "...", "text": "..."}
"""
import json
import subprocess
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
ROOTS = [Path(p) for p in sys.argv[2:]]
items = []


def run(cmd, cwd, tool="Bash", timeout=120):
    try:
        r = subprocess.run(["bash", "-c", cmd], cwd=cwd, capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
        text = (r.stdout or "") + (("\n" + r.stderr) if r.stderr else "")
    except Exception:  # noqa: BLE001
        text = ""
    if len(text) > 600:
        items.append({"tool": tool, "cmd": cmd, "text": text[:60000]})


def cat_n(path, limit=2000):
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:  # noqa: BLE001
        return
    body = "\n".join(f"{i + 1:>6}→{ln}" for i, ln in enumerate(lines[:limit]))
    if len(body) > 600:
        items.append({"tool": "Read", "cmd": str(path), "text": body})


SKIP = (".git", "node_modules", "target", "dist", "__pycache__")

for root in ROOTS:
    if not root.exists():
        continue
    run("git log -n 120 --stat", root)
    run("git log -n 300 --pretty=format:'%h %an %ad %s' --date=iso", root)
    run("git diff HEAD~15 HEAD", root)
    run("git status", root)
    run("ls -la", root)
    run("find . -type f -not -path './.git/*' | head -600", root, "Glob")
    run("grep -rn 'fn \\|def \\|function ' --include=*.rs --include=*.py --include=*.ts --include=*.tsx . | head -400", root, "Grep")
    run("grep -rn 'TODO\\|FIXME\\|error\\|Error' --include=*.rs --include=*.py --include=*.ts --include=*.tsx . | head -300", root, "Grep")
    run("python -m pytest -x -q 2>&1 | head -200", root)
    run("python -m pytest -v 2>&1 | head -400", root)
    run("pip list 2>&1", root)
    run("pip list --format=json 2>&1", root)
    run("tasklist", root)
    run("npm ls --all 2>&1 | head -500", root)
    n = 0
    for ext in ("*.py", "*.rs", "*.ts", "*.tsx", "*.md", "*.json", "*.toml", "*.yml"):
        for p in sorted(root.rglob(ext)):
            if any(s in p.parts for s in SKIP):
                continue
            if p.stat().st_size < 1500 or p.stat().st_size > 400000:
                continue
            cat_n(p)
            n += 1
            if n > 40:
                break
        if n > 40:
            break

for root in ROOTS:
    for name in ("package-lock.json", "src-tauri/tauri.conf.json", "tsconfig.json"):
        p = root / name
        if p.exists() and p.stat().st_size > 800:
            items.append({"tool": "Bash", "cmd": f"cat {name}",
                          "text": p.read_text(encoding="utf-8", errors="replace")[:80000]})

with open(OUT, "w", encoding="utf-8") as f:
    for it in items:
        f.write(json.dumps(it) + "\n")
by = {}
for it in items:
    by[it["tool"]] = by.get(it["tool"], 0) + len(it["text"])
print(len(items), sum(by.values()), by)
