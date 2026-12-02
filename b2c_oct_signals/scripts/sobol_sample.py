"""Sobol (scrambled, low-discrepancy) sample of N calls per day from output/month_calls.jsonl.
Each call gets 3 coordinates in [0,1): time-of-day rank, duration rank, agent rank (agents ordered by a hash so busy agents take proportionally more of the unit cube).
Sobol points are taken in order and each is matched to its nearest unused call, so ANY PREFIX (first 300, first 600 ...) is itself well spread over time, call length and agents.
  /usr/bin/python3 -I scripts/sobol_sample.py --n 1000"""
import json, argparse, collections as C, hashlib, os
import numpy as np
from scipy.stats import qmc
ap = argparse.ArgumentParser(); ap.add_argument("--n", type=int, default=1000); a = ap.parse_args()
HERE = os.path.dirname(os.path.abspath(__file__))
rows = [json.loads(l) for l in open(os.path.join(HERE, "..", "output", "month_calls.jsonl"))]
by = C.defaultdict(list)
for r in rows: by[r["call_start"][:10]].append(r)
rank = lambda v: (np.argsort(np.argsort(v, kind="stable"), kind="stable") + .5) / len(v)
plan = {}
for day, cs in sorted(by.items()):
    t = np.array([int(c["call_start"][11:13]) * 3600 + int(c["call_start"][14:16]) * 60 + int(c["call_start"][17:19]) for c in cs], float)
    d = np.array([c["duration_sec"] for c in cs], float)
    ah = {ag: int(hashlib.md5(str(ag).encode()).hexdigest()[:8], 16) for ag in {c["agent_id"] for c in cs}}
    order = sorted(ah, key=ah.get); pos = {ag: i for i, ag in enumerate(order)}
    ag = np.array([pos[c["agent_id"]] for c in cs], float)
    X = np.c_[rank(t), rank(d), rank(ag + np.random.RandomState(1).rand(len(cs)) * .5)]
    n = min(a.n, len(cs)); m = int(np.ceil(np.log2(n)))
    P = qmc.Sobol(d=3, scramble=True, seed=int(day.replace("-", ""))).random_base2(m)[:n]
    free = np.ones(len(cs), bool); pick = []
    for p in P:
        dist = ((X - p) ** 2).sum(1); dist[~free] = 9
        i = int(dist.argmin()); free[i] = False; pick.append(cs[i]["call_id"])
    plan[day] = pick
json.dump(plan, open(os.path.join(HERE, "..", "output", "sample_plan.json"), "w"))
# balance check: first 300 vs whole day
for day, pick in plan.items():
    cs = {c["call_id"]: c for c in by[day]}
    s = [cs[i] for i in pick[:300]]
    f = lambda L, g: round(100 * sum(g(c) for c in L) / len(L))
    hr = lambda c: int(c["call_start"][11:13]) < 12
    print(day, len(by[day]), "first300: outbound%", f(s, lambda c: c["direction"] == "OUTBOUND"), "vs", f(by[day], lambda c: c["direction"] == "OUTBOUND"),
          "| before-noon%", f(s, hr), "vs", f(by[day], hr), "| Hot%", f(s, lambda c: c["d_lead"] == "Hot"), "vs", f(by[day], lambda c: c["d_lead"] == "Hot"),
          "| mean sec", round(np.mean([c["duration_sec"] for c in s])), "vs", round(np.mean([c["duration_sec"] for c in by[day]])))
