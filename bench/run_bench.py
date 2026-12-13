"""Benchmark: whole-session input tokens with and without compression.

Metric (printed in full so nothing is hidden):
  session input tokens = sum over every turn of the tokens in that turn's
  request (what you are billed for before prompt-cache discounts).
Each turn's request is compressed independently, the way the proxy does it.

usage: python bench/run_bench.py corpus.jsonl [--headroom] [--sessions 6] [--turns 30]
Token counter: tiktoken cl100k_base if importable, else chars/3.5 (same
counter is applied to every engine, so ratios are comparable).
"""
import copy
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tokensaver import engine  # noqa: E402

args = sys.argv[1:]
corpus = [json.loads(x) for x in open(args[0], encoding="utf-8")]
use_headroom = "--headroom" in args
n_sessions = int(args[args.index("--sessions") + 1]) if "--sessions" in args else 6
n_turns = int(args[args.index("--turns") + 1]) if "--turns" in args else 30
out_json = args[args.index("--out") + 1] if "--out" in args else None

try:
    import tiktoken
    _enc = tiktoken.get_encoding("cl100k_base")

    def count(s):
        return len(_enc.encode(s, disallowed_special=()))
    COUNTER = "tiktoken cl100k_base"
except Exception:  # noqa: BLE001
    def count(s):
        return int(len(s) / 3.5) + 1
    COUNTER = "chars/3.5"


def body_tokens(body):
    n = 0
    for m in body["messages"]:
        c = m["content"]
        if isinstance(c, str):
            n += count(c)
            continue
        for b in c:
            t = b.get("type")
            if t == "text":
                n += count(b["text"])
            elif t == "tool_use":
                n += count(json.dumps(b["input"], ensure_ascii=False)) + 8
            elif t == "tool_result":
                cc = b["content"]
                n += count(cc if isinstance(cc, str) else "\n".join(x.get("text", "") for x in cc)) + 6
    return n


def make_session(rng):
    """Interleave tool uses the way an agent does: ~half Read, rest shell/search."""
    reads = [c for c in corpus if c["tool"] == "Read"]
    others = [c for c in corpus if c["tool"] != "Read"]
    msgs = [{"role": "user", "content": "Investigate the codebase and fix the failing tests."}]
    used_reads = []
    for i in range(n_turns):
        if rng.random() < 0.5 and reads:
            it = rng.choice(used_reads) if used_reads and rng.random() < 0.2 else rng.choice(reads)
            used_reads.append(it)
            name, inp = "Read", {"file_path": it["cmd"]}
        else:
            it = rng.choice(others)
            name, inp = ("Bash", {"command": it["cmd"]}) if it["tool"] == "Bash" else (it["tool"], {"pattern": it["cmd"]})
        tid = f"toolu_{i:04d}"
        msgs.append({"role": "assistant", "content": [
            {"type": "text", "text": f"Let me look at this (step {i})."},
            {"type": "tool_use", "id": tid, "name": name, "input": inp}]})
        msgs.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": it["text"]}]})
    return msgs


def run_engine(name, fn, sessions):
    total_in = total_out = 0
    t0 = time.time()
    for msgs in sessions:
        for k in range(1, n_turns + 1):
            req = {"model": "claude", "messages": copy.deepcopy(msgs[: 2 * k + 1])}
            before = body_tokens(req)
            after = body_tokens(fn(req))
            total_in += before
            total_out += after
    dt = time.time() - t0
    return total_in, total_out, dt


def mine(req):
    return engine.compress_request(req)[0]


def headroom_fn():
    from headroom import compress, CompressConfig
    prof = args[args.index('--hr-profile') + 1] if '--hr-profile' in args else None
    cfg = CompressConfig(savings_profile=prof) if prof else CompressConfig()

    def fn(req):
        try:
            r = compress(req["messages"], model="claude-sonnet-4-5-20250929", config=cfg)
            return {"messages": r.messages}
        except Exception as exc:  # noqa: BLE001
            print("headroom error:", exc, file=sys.stderr)
            return req
    return fn


rng = random.Random(7)
sessions = [make_session(rng) for _ in range(n_sessions)]
rows = []
base_in, _, _ = run_engine("none", lambda r: r, sessions[:1])  # warm tokenizer
for name, fn in [("AI Token Saver", mine)] + ([("Headroom 0.45.0" + (" / " + args[args.index("--hr-profile") + 1] if "--hr-profile" in args else ""), headroom_fn())] if use_headroom else []):
    tin, tout, dt = run_engine(name, fn, sessions)
    rows.append({"engine": name, "input_tokens": tin, "output_tokens": tout,
                 "saved_pct": round(100 * (1 - tout / tin), 1), "seconds": round(dt, 1)})
print(f"counter={COUNTER} sessions={n_sessions} turns={n_turns}")
print(f"{'engine':<20}{'baseline tok':>14}{'after tok':>12}{'saved':>8}{'sec':>7}")
for r in rows:
    print(f"{r['engine']:<20}{r['input_tokens']:>14}{r['output_tokens']:>12}{r['saved_pct']:>7}%{r['seconds']:>7}")
if out_json:
    json.dump({"counter": COUNTER, "sessions": n_sessions, "turns": n_turns, "rows": rows},
              open(out_json, "w"), indent=1)
