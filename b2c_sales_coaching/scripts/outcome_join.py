"""Join Claude's flags to delivery outcomes (counting only; no judging). Output: output/outcome_join.json + printed table."""
import json, collections, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import OUT, tier, load_reads
O = json.load(open(f"{OUT}/outcomes.json"))
RET = {"return_requested", "cancellation_requested", "process_for_return", "return_manifest_created", "return_in_transit", "returned", "missing"}
HOLD = {"hold", "hold_by_saathi"}
def outcome(oid):
    ev = {x[0] for p in O.get(oid, {}).values() for x in p["history"]} | {p["status"] for p in O.get(oid, {}).values()}
    if ev & RET: return "return_cancel"
    if ev & HOLD: return "hold"
    if "delivered" in ev: return "delivered"
    return "open"
reads = [r for r in load_reads() if "2026-10-01" <= r["day"] <= "2026-10-03"]
def grp(r):
    ts = {tier(f["code"], f["severity"]) for f in r["read"]["flags"]}
    return "T1 conduct" if 1 in ts else "T2 only" if 2 in ts else "T3 only" if 3 in ts else "no flag"
tab = collections.defaultdict(collections.Counter); bycode = collections.defaultdict(collections.Counter)
for r in reads:
    o = outcome(r["order_id"]); tab[grp(r)][o] += 1; tab["ALL"][o] += 1
    for c in {f["code"] for f in r["read"]["flags"]}: bycode[c][o] += 1
    bycode["(no flag at all)" if not r["read"]["flags"] else "(any flag)"][o] += 1
def row(n, c):
    t = sum(c.values()); bad = c["return_cancel"] + c["hold"]
    return f"{n:28s} n={t:3d}  return/cancel {100*c['return_cancel']/t:4.1f}%  hold {100*c['hold']/t:4.1f}%  either {100*bad/t:4.1f}%  delivered {100*c['delivered']/t:4.1f}%  still open {100*c['open']/t:4.1f}%"
for k in ("T1 conduct", "T2 only", "T3 only", "no flag", "ALL"): print(row(k, tab[k]))
print()
for k, c in sorted(bycode.items(), key=lambda x: -sum(x[1].values())): print(row(k, c))
json.dump({"groups": {k: dict(v) for k, v in tab.items()}, "codes": {k: dict(v) for k, v in bycode.items()}}, open(f"{OUT}/outcome_join.json", "w"))
