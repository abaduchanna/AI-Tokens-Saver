"""AI Token Saver compression engine.

Pure standard library. Deterministic: the same input text always produces the
same output, so provider prompt caches stay valid between turns.

Two layers:

* ``compress_text``    stateless, per tool output (logs, JSON, grep, listings).
* ``compress_request`` conversation level: ages out stale tool results and
  stubs superseded file reads. The aging boundary moves in steps of
  ``Config.quantum`` results, not every turn, so a cached prefix is only
  rewritten once per step.

Never touched: system prompt, tool definitions, user text, assistant text,
thinking blocks, and the content of recent ``Read`` results (an Edit must be
able to match the file text exactly).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

CHARS_PER_TOKEN = 3.5


def est_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 1


@dataclass
class Config:
    enabled: bool = True
    keep_recent: int = 8        # newest tool results kept at "recent" fidelity
    quantum: int = 4            # aging boundary advances in steps of this size
    min_chars: int = 1200       # never touch outputs shorter than this
    budget: int = 5000          # char budget for one non-Read output (recent)
    aged_budget: int = 700      # char budget once a result has aged
    aged_read_lines: int = 6    # lines of an aged Read that stay visible
    tools_exempt: tuple = ()    # tool names never compressed


@dataclass
class Stats:
    items: int = 0
    chars_before: int = 0       # tool-result text only
    chars_after: int = 0
    body_before: int = 0        # whole serialized request
    body_after: int = 0
    by_kind: dict = field(default_factory=dict)

    @property
    def tokens_saved(self) -> int:
        return int((self.body_before - self.body_after) / CHARS_PER_TOKEN)


# --------------------------------------------------------------------------
# text cleaning

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_NUM = re.compile(r"0x[0-9a-fA-F]+|\d+(?:\.\d+)?")
_IMPORTANT = re.compile(
    r"error|fail|exception|traceback|panic|fatal|warn|assert|denied|not found|"
    r"cannot|can't|undefined|unresolved|exit code|caused by|✗|✘|×|\bFAIL\b|\bE\s{2,}",
    re.I)
_CODE_LINE = re.compile(r"^\s*\d+[→\t]")
_GREP_LINE = re.compile(r"^((?:[A-Za-z]:)?[^:\n]+?):(\d+)[:-](.*)$")


def clean(text: str) -> str:
    """Lossless-for-meaning cleanup: ANSI, progress-bar overwrites, trailing
    spaces, runs of blank lines."""
    if "\x1b" in text:
        text = _ANSI.sub("", text)
    text = text.replace("\r\n", "\n")
    out, blank = [], 0
    for ln in text.split("\n"):
        if "\r" in ln:
            parts = [p for p in ln.split("\r") if p.strip()]
            ln = parts[-1] if parts else ""
        ln = ln.rstrip()
        if not ln:
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        out.append(ln)
    return "\n".join(out).strip("\n")


def _cut(line: str, n: int = 260) -> str:
    if len(line) <= n:
        return line
    return f"{line[: int(n * 0.65)]} …[{len(line) - n} chars]… {line[-int(n * 0.25):]}"


def _marker(n: int) -> str:
    return f"[… {n} line{'s' if n != 1 else ''} omitted …]"


# --------------------------------------------------------------------------
# per-kind compressors

def _collapse_runs(lines: list[str]) -> list[str]:
    """Collapse consecutive identical / same-template lines."""
    out: list[str] = []
    i, n = 0, len(lines)
    while i < n:
        key = _NUM.sub("#", lines[i])
        j = i + 1
        while j < n and _NUM.sub("#", lines[j]) == key:
            j += 1
        run = j - i
        if run >= 3 and lines[i].strip():
            out.append(lines[i])
            if lines[i] == lines[j - 1]:
                out.append(f"  [× {run - 1} identical]")
            else:
                out.append(f"  [× {run - 2} similar]")
                out.append(lines[j - 1])
        else:
            out.extend(lines[i:j])
        i = j
    return out


def _select(lines: list[str], budget: int, head: int, tail: int) -> list[str]:
    """Keep head, tail and important lines (with one line of context) until
    the char budget is reached; mark everything else as omitted."""
    n = len(lines)
    keep = [False] * n
    spent = 0

    def take(i: int) -> None:
        nonlocal spent
        if not keep[i]:
            keep[i] = True
            spent += min(len(lines[i]), 260) + 1

    for i in range(min(head, n)):
        take(i)
    for i in range(max(0, n - tail), n):
        take(i)
    for i, ln in enumerate(lines):
        if spent >= budget:
            break
        if _IMPORTANT.search(ln):
            for k in (i - 1, i, i + 1):
                if 0 <= k < n:
                    take(k)
    out, gap = [], 0
    for i, ln in enumerate(lines):
        if keep[i]:
            if gap:
                out.append(_marker(gap))
                gap = 0
            out.append(_cut(ln))
        else:
            gap += 1
    if gap:
        out.append(_marker(gap))
    return out


def _log(text: str, budget: int) -> str:
    lines = _collapse_runs([_cut(x) for x in text.split("\n")])
    body = "\n".join(lines)
    if len(body) <= budget:
        return body
    return "\n".join(_select(lines, budget, head=12, tail=18))


def _shrink_json(o, depth=0):
    if isinstance(o, list):
        if len(o) > 8:
            head = [_shrink_json(x, depth + 1) for x in o[:4]]
            return head + [f"…+{len(o) - 5} more items…", _shrink_json(o[-1], depth + 1)]
        return [_shrink_json(x, depth + 1) for x in o]
    if isinstance(o, dict):
        return {k: _shrink_json(v, depth + 1) for k, v in o.items()}
    if isinstance(o, str) and len(o) > 240:
        return f"{o[:160]}…[{len(o) - 200} chars]…{o[-40:]}"
    return o


def _json(text: str, budget: int):
    try:
        obj = json.loads(text)
    except Exception:
        return None
    mini = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    if len(mini) <= budget:
        return mini
    return json.dumps(_shrink_json(obj), separators=(",", ":"), ensure_ascii=False)


def _grep(lines: list[str], budget: int, per_file: int) -> str:
    groups: dict[str, list[str]] = {}
    order: list[str] = []
    other: list[str] = []
    for ln in lines:
        m = _GREP_LINE.match(ln)
        if not m:
            other.append(ln)
            continue
        f = m.group(1)
        if f not in groups:
            groups[f] = []
            order.append(f)
        groups[f].append(f"{m.group(2)}: {_cut(m.group(3).strip(), 200)}")
    out, spent = [], 0
    for f in order:
        rows = list(dict.fromkeys(groups[f]))
        out.append(f)
        for r in rows[:per_file]:
            out.append("  " + r)
        if len(rows) > per_file:
            out.append(f"  [… +{len(rows) - per_file} more matches in this file]")
        spent = sum(len(x) + 1 for x in out)
        if spent > budget:
            rest = len(order) - order.index(f) - 1
            if rest:
                out.append(f"[… {rest} more files with matches omitted; narrow the pattern …]")
            break
    out.extend(_cut(x) for x in other[:20])
    return "\n".join(out)


def _paths(lines: list[str], budget: int) -> str:
    by_dir: dict[str, list[str]] = {}
    order: list[str] = []
    for ln in lines:
        s = ln.strip().replace("\\", "/")
        d, _, base = s.rpartition("/")
        if d not in by_dir:
            by_dir[d] = []
            order.append(d)
        by_dir[d].append(base)
    out, spent = [], 0
    for d in order:
        names = by_dir[d]
        shown = names[:25]
        extra = f" …+{len(names) - 25}" if len(names) > 25 else ""
        row = f"{d}/: {' '.join(shown)}{extra}" if d else " ".join(shown) + extra
        out.append(row)
        spent += len(row) + 1
        if spent > budget * 2:
            out.append(f"[… {len(order) - len(out)} more directories omitted …]")
            break
    return "\n".join(out)


def _kind(text: str, lines: list[str], tool: str | None) -> str:
    if tool == "Read":
        return "code"
    probe = [x for x in lines[:30] if x.strip()]
    if probe and sum(bool(_CODE_LINE.match(x)) for x in probe) >= 0.7 * len(probe):
        return "code"
    s = text.lstrip()
    if s[:1] in "{[" and len(text) < 3_000_000:
        return "json"
    if probe and sum(bool(_GREP_LINE.match(x)) for x in probe) >= 0.6 * len(probe):
        return "grep"
    if tool == "Glob" or (
        len(lines) > 30
        and sum(1 for x in probe if " " not in x.strip() and ("/" in x or "\\" in x))
        >= 0.8 * len(probe)
    ):
        return "paths"
    return "log"


def compress_text(text: str, tool: str | None = None, cfg: Config | None = None,
                  aged: bool = False, path: str | None = None):
    """Return (new_text, kind). Never returns something longer than input."""
    cfg = cfg or Config()
    if not cfg.enabled or len(text) < cfg.min_chars or (tool in cfg.tools_exempt):
        return text, "skip"
    lines0 = text.split("\n")
    kind = _kind(text, lines0, tool)
    if kind == "code":
        if not aged:
            return text, "code"           # exact text must survive for Edit
        keep = cfg.aged_read_lines
        if len(lines0) <= keep + 2:
            return text, "code"
        where = f" of {path}" if path else ""
        new = "\n".join(lines0[:keep]) + (
            f"\n[… {len(lines0) - keep} more lines omitted: earlier Read{where}; "
            f"Read it again if you need them …]")
        return new, "code-aged"
    cleaned = clean(text)
    budget = cfg.aged_budget if aged else cfg.budget
    lines = cleaned.split("\n")
    if kind == "json":
        r = _json(cleaned, budget if aged else budget * 2)
        new = r if r is not None else _log(cleaned, budget)
        if aged and len(new) > budget:
            new = new[: int(budget * 0.7)] + f" …[{len(new) - budget} chars omitted]… " + new[-int(budget * 0.2):]
    elif kind == "grep":
        new = _grep(lines, budget, 4 if aged else 10)
    elif kind == "paths":
        new = _paths(lines, budget)
    else:
        new = _log(cleaned, budget)
    if aged and len(new) > budget * 1.3:
        ls = new.split("\n")
        new = "\n".join(_select(ls, budget, head=5, tail=6))
    if len(new) >= len(text):
        return text, kind
    return new, kind


# --------------------------------------------------------------------------
# conversation level

def _result_text(block: dict):
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list) and c and all(isinstance(x, dict) and x.get("type") == "text" for x in c):
        return "\n".join(x.get("text", "") for x in c)
    return None


def _set_result_text(block: dict, new: str) -> None:
    c = block.get("content")
    if isinstance(c, str):
        block["content"] = new
    else:
        first = dict(c[0])
        first["text"] = new
        block["content"] = [first]


def compress_request(body: dict, cfg: Config | None = None):
    """Compress an Anthropic /v1/messages request body in place.
    Returns (body, Stats). Falls through unchanged on any unexpected shape."""
    cfg = cfg or Config()
    st = Stats()
    msgs = body.get("messages")
    if not cfg.enabled or not isinstance(msgs, list):
        return body, st
    st.body_before = len(json.dumps(body, ensure_ascii=False))

    uses: dict[str, tuple[str, dict]] = {}
    results: list[tuple[int, int]] = []          # (msg index, block index)
    file_events: dict[str, list[int]] = {}       # path -> message indexes (read/edit/write)
    for mi, m in enumerate(msgs):
        c = m.get("content") if isinstance(m, dict) else None
        if not isinstance(c, list):
            continue
        for bi, b in enumerate(c):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                uses[b.get("id", "")] = (b.get("name", ""), inp)
                p = inp.get("file_path") or inp.get("path")
                if p and b.get("name") in ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit"):
                    file_events.setdefault(p, []).append(mi)
            elif b.get("type") == "tool_result":
                results.append((mi, bi))

    total = len(results)
    aged_n = 0
    if total > cfg.keep_recent + cfg.quantum:
        aged_n = ((total - cfg.keep_recent) // cfg.quantum) * cfg.quantum

    for idx, (mi, bi) in enumerate(results):
        block = msgs[mi]["content"][bi]
        if block.get("is_error"):
            continue
        text = _result_text(block)
        if not text:
            continue
        name, inp = uses.get(block.get("tool_use_id", ""), ("", {}))
        path = inp.get("file_path") or inp.get("path")
        aged = idx < aged_n
        stale = False
        if name == "Read" and path:
            stale = any(e > mi for e in file_events.get(path, ()))
        if stale and len(text) > 300:
            new = f"[… earlier Read of {path} omitted: file was read or changed again later …]"
            kind = "stale-read"
        else:
            new, kind = compress_text(text, name or None, cfg, aged=aged, path=path)
        st.items += 1
        st.chars_before += len(text)
        if new is not text and len(new) < len(text):
            _set_result_text(block, new)
            st.chars_after += len(new)
            st.by_kind[kind] = st.by_kind.get(kind, 0) + (len(text) - len(new))
        else:
            st.chars_after += len(text)
    st.body_after = len(json.dumps(body, ensure_ascii=False))
    return body, st


def _openai_texts(body: dict):
    """Yield (container, key) pairs holding tool output strings for the
    OpenAI chat-completions and responses formats."""
    for m in body.get("messages") or ():
        if isinstance(m, dict) and m.get("role") == "tool" and isinstance(m.get("content"), str):
            yield m, "content"
    inp = body.get("input")
    if isinstance(inp, list):
        for it in inp:
            if isinstance(it, dict) and it.get("type") == "function_call_output" and isinstance(it.get("output"), str):
                yield it, "output"


def compress_openai(body: dict, cfg: Config | None = None):
    cfg = cfg or Config()
    st = Stats()
    if not cfg.enabled:
        return body, st
    st.body_before = len(json.dumps(body, ensure_ascii=False))
    slots = list(_openai_texts(body))
    total = len(slots)
    aged_n = 0
    if total > cfg.keep_recent + cfg.quantum:
        aged_n = ((total - cfg.keep_recent) // cfg.quantum) * cfg.quantum
    for idx, (box, key) in enumerate(slots):
        text = box[key]
        new, kind = compress_text(text, None, cfg, aged=idx < aged_n)
        st.items += 1
        st.chars_before += len(text)
        if len(new) < len(text):
            box[key] = new
            st.chars_after += len(new)
            st.by_kind[kind] = st.by_kind.get(kind, 0) + (len(text) - len(new))
        else:
            st.chars_after += len(text)
    st.body_after = len(json.dumps(body, ensure_ascii=False))
    return body, st
