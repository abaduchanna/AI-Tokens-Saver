"""Savings per preset, with and without Claude Code's fixed prefix
(system prompt + tool schemas, ~21.8k tokens measured on a real request)."""
import sys, json
sys.argv = ['x', 'bench/corpus.jsonl', '--sessions', '4', '--turns', '20']
src = open('bench/run_bench.py', encoding='utf-8').read().split("rng = random.Random(7)")[0]
exec(compile(src, 'rb', 'exec'))
import random
from tokensaver import config
from tokensaver.engine import Config, compress_request
FIXED = 21800
rng = random.Random(7); sessions = [make_session(rng) for _ in range(4)]
res = {}
for name, (kr, q, b, ab) in config.PRESETS.items():
    cfg = Config(keep_recent=kr, quantum=q, budget=b, aged_budget=ab)
    ti, to, dt = run_engine(name, lambda r: compress_request(r, cfg)[0], sessions)
    reqs = 4 * 20
    res[name] = {"messages_only_pct": round(100 * (1 - to / ti), 1),
                 "with_fixed_prefix_pct": round(100 * (1 - (to + FIXED * reqs) / (ti + FIXED * reqs)), 1)}
print(json.dumps(res, indent=1)); json.dump(res, open('bench/result_presets.json', 'w'), indent=1)
