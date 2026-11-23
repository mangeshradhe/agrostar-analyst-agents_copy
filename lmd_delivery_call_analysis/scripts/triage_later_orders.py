"""
Script pass over the 'farmer did not say cancel' orders (output/later_orders/timelines.json),
before reading them by hand. For each order: the date the farmer asked for on the last call
before the partner's request, whether the partner returned before that date, and whether the
farmer said cancel on ANY call (before or after). Orders already in the 260 are dropped.
Writes output/later_orders/triage.json and compact.txt (for reading).
Usage: python3 scripts/triage_later_orders.py
"""
import collections as C
import json
import os
import re
from datetime import datetime as D

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "output", "later_orders")
P = lambda s: D.fromisoformat(str(s)[:19])
T = json.load(open(os.path.join(OUT, "timelines.json"), encoding="utf-8"))
done = {o["order_id"] for o in json.load(open(os.path.join(BASE, "output", "saved_orders", "timelines.json"), encoding="utf-8"))}
CALL = re.compile(r"^(\w+) by=(\w+) date=(\S+) alt=(\S+) dur=(\d+)s :: (.*)$", re.S)

rows, lines = [], []
for o in T:
    if o["order_id"] in done:
        continue
    fa = min(P(x) for x in o["flagged_request_at"])
    calls = []
    for x in o["timeline"]:
        if x["what"] == "CALL":
            m = CALL.match(x["detail"])
            calls.append({"at": P(x["at"]), "out": m[1], "by": m[2], "date": m[3], "alt": m[4], "sum": m[6]})
    before = [c for c in calls if c["at"] <= fa]
    later = [c for c in before if c["out"] in ("DELIVERY_ON_HOLD", "DELIVERY_CONFIRMED")]
    last = later[-1] if later else None
    dates = [d for d in ((last["date"], last["alt"]) if last else ()) if d[:4] == "2026"]
    asked = max(dates) if dates else None
    farmer_no = [c for c in calls if c["out"] == "DELIVERY_CANCELLED" and c["by"] == "FARMER"]
    yes_after = [c for c in calls if c["at"] > fa and c["out"] == "DELIVERY_CONFIRMED"]
    st = [x for x in o["timeline"] if x["what"] == "STATUS" and P(x["at"]) == fa]
    reason = next((x["detail"].split('reason="')[1].rstrip('"') for x in st if 'reason="' in x["detail"]), "(none)")
    if farmer_no:
        bucket = "farmer said cancel on some call"
    elif asked and fa.date().isoformat() < asked:
        bucket = "returned BEFORE the farmer's date"
    elif asked and fa.date().isoformat() == asked:
        bucket = "returned ON the farmer's date"
    elif asked:
        bucket = "returned AFTER the farmer's date"
    else:
        bucket = "no date on the call"
    rows.append({"order": o["order_id"], "type": o["type"], "req_at": fa.isoformat(), "reason": reason,
                 "asked": asked, "days_early": (D.fromisoformat(asked) - D.fromisoformat(fa.date().isoformat())).days if asked else None,
                 "bucket": bucket, "n_calls": len(calls), "n_after": sum(c["at"] > fa for c in calls),
                 "yes_after": len(yes_after), "farmer_no": len(farmer_no)})
    lines.append(f"#{len(rows)-1} {o['order_id']} {o['type']} req={fa:%m-%d %H:%M} reason={reason} asked={asked} [{bucket}]")
    for x in o["timeline"]:
        d = x["detail"]
        if x["what"] == "CALL" or "[APP" in d and not d.startswith("verified") or d.startswith(("delivered", "returned ")):
            lines.append(f"  {x['at'][5:16]} {d[:260]}")
json.dump(rows, open(os.path.join(OUT, "triage.json"), "w", encoding="utf-8"), indent=1)
open(os.path.join(OUT, "compact.txt"), "w", encoding="utf-8").write("\n".join(lines))
print(len(rows), "orders")
for t in ("FC", "DVS", None):
    R = [r for r in rows if t is None or r["type"] == t]
    print(t or "ALL", len(R), C.Counter(r["bucket"] for r in R).most_common())
E = [r["days_early"] for r in rows if r["bucket"].startswith("returned BEFORE")]
print("days early:", C.Counter(min(x, 5) for x in E))
print("reasons (before-date):", C.Counter(r["reason"].strip().capitalize() for r in rows if r["bucket"].startswith("returned BEFORE")).most_common(6))
print("yes after request:", sum(r["yes_after"] > 0 for r in rows))
