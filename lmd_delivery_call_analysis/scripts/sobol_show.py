"""Print the next unread transcripts of the 600 Sobol sample, up to a character cap.
Queue order interleaves the 6 slices so any finished subset is balanced.
Usage: /usr/bin/python3 scripts/sobol_show.py [cap_chars=30000]"""
import json, os, sys, collections
B = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
O = os.path.join(B, "output")
samp = json.load(open(os.path.join(O, "sobol_sample_600.json")))["sample"]
by = collections.defaultdict(list)
for r in samp: by[(r["segment"], r["slice"])].append(r)
keys = sorted(by); queue = []
for i in range(max(len(v) for v in by.values())):
    for k in keys:
        if i < len(by[k]): queue.append(by[k][i])
rp = os.path.join(O, "sobol_reads.jsonl")
done = {json.loads(l)["call_id"] for l in open(rp, encoding="utf-8")} if os.path.exists(rp) else set()
todo = [r for r in queue if r["call_id"] not in done]
tr = {r["call_id"]: r["transcript"] for r in json.load(open(os.path.join(O, "lmd_sales_calls.json"))) if r.get("transcript")}
cap = int(sys.argv[1]) if len(sys.argv) > 1 else 30000
used = shown = 0
for r in todo:
    t = "\n".join(f"{w}: {x}" for w, x in tr[r["call_id"]])
    if shown and used + len(t) > cap: break
    print(f"##### {r['call_id']}  [{r['segment']}/{r['slice']}]  {r['state']} | {r['product_group']} | Rs{int(r['order_value'])}")
    print(t); print(); used += len(t); shown += 1
print(f"[{shown} shown; {len(todo)-shown} remaining; {len(done)} done of {len(queue)}]", file=sys.stderr)
