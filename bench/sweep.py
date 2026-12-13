import sys, runpy
sys.argv=['x','bench/corpus.jsonl','--sessions','4','--turns','20']
import json
src=open('bench/run_bench.py',encoding='utf-8').read().split("rng = random.Random(7)")[0]
exec(compile(src,'rb','exec'))
rng=random.Random(7); sessions=[make_session(rng) for _ in range(4)]
from tokensaver.engine import Config, compress_request
for kr,q,b,ab in [(8,4,5000,700),(6,3,4000,500),(4,2,3000,400),(4,2,2500,300),(3,2,2000,250)]:
    cfg=Config(keep_recent=kr,quantum=q,budget=b,aged_budget=ab)
    ti,to,dt=run_engine('x',lambda r:compress_request(r,cfg)[0],sessions)
    print(kr,q,b,ab,round(100*(1-to/ti),1))
