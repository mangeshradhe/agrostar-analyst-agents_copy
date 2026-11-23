"""
Full per-order timelines for orders flagged "Against call: farmer wanted delivery" that ended
returned/cancelled (Oct 2026 partner funnel). Every audited call on the order (any time), every
status change, every dial -- so a reader can check ALL conversations, not just the last one
before the partner's request.

Reads output/partner_funnel/*.json; writes <out>/timelines.json + timelines.txt.
Usage: python3 scripts/build_saved_order_timelines.py                       (the 260: "farmer wanted delivery")
       python3 scripts/build_saved_order_timelines.py "Against call: farmer did not say cancel" later_orders
"""
import collections as C
import json
import os
import sys
from datetime import datetime as D

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(BASE, "output", "partner_funnel")
VERDICT = sys.argv[1] if len(sys.argv) > 1 else "Against call: farmer wanted delivery"
OUT = os.path.join(BASE, "output", sys.argv[2] if len(sys.argv) > 2 else "saved_orders")
os.makedirs(OUT, exist_ok=True)


def load(n):
    with open(os.path.join(SRC, n), encoding="utf-8") as f:
        return json.load(f)


def P(s):
    return D.fromisoformat(str(s)[:19]) if s else None


ev = load("events_debug.json")
flag = sorted({e["order_id"] for e in ev if e["kind"] != "hold"
               and e["verdict"] == VERDICT
               and e["outcome"] == "Returned / cancelled"})
fs = set(flag)
pk = [p for p in load("packages.json") if p["order_id"] in fs]
pkg_order = {p["package_id"]: p["order_id"] for p in pk}
meta = {p["order_id"]: p for p in pk}
rect = load("recording_times.json")

hist, auds, logs = C.defaultdict(list), C.defaultdict(list), C.defaultdict(list)
for h in load("history.json"):
    if h["package_id"] in pkg_order:
        hist[pkg_order[h["package_id"]]].append(h)
for a in load("audits.json"):
    if a["package_id"] in pkg_order and not a["to_saathi"]:
        a["end"] = P(a["call_end"]) or P(rect.get(a["call_id"]))
        auds[pkg_order[a["package_id"]]].append(a)
for l in load("call_log.json"):
    if l["package_id"] in pkg_order:
        logs[pkg_order[l["package_id"]]].append(l)

flagged_at = C.defaultdict(list)
for e in ev:
    if e["order_id"] in fs and e["verdict"] == VERDICT:
        flagged_at[e["order_id"]].append(str(e["at"]))

out, lines = [], []
for oid in flag:
    m = meta[oid]
    rows = []
    for h in hist[oid]:
        rows.append((P(h["created_on"]), "STATUS", f'{h["delivery_status"]} [{h["platform"]}/{h["channel"]}]'
                     + (f' reason="{h["reason"]}"' if h["reason"] else "")))
    for a in auds[oid]:
        rows.append((a["end"] or D(1900, 1, 1), "CALL",
                     f'{a["call_outcome"]} by={a["action_initiated_by"]} date={a["delivery_date"] or "-"}'
                     f' alt={a["alternate_delivery_date"] or "-"} dur={a["dur_s"]}s :: {a["summary"]}'))
    dials = len(logs[oid])
    talk = sum(1 for l in logs[oid] if (l["conversationDuration"] or 0) > 0)
    rows.sort(key=lambda r: r[0])
    rec = {"order_id": oid, "type": m["pkg_type"], "partner": m["to_franchise_id"],
           "state": m["state"], "flagged_request_at": flagged_at[oid], "dials": dials, "dials_talk": talk,
           "audits": len(auds[oid]),
           "timeline": [{"at": str(t), "what": k, "detail": d} for t, k, d in rows]}
    out.append(rec)
    lines.append(f'=== {oid} {m["pkg_type"]} partner={m["to_franchise_id"]} dials={dials} talk={talk} '
                 f'audits={len(auds[oid])} flagged={",".join(x[5:16] for x in flagged_at[oid])}')
    for t, k, d in rows:
        lines.append(f'  {str(t)[5:16]} {k:6} {d}')

with open(os.path.join(OUT, "timelines.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
with open(os.path.join(OUT, "timelines.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print(len(out), "orders;", sum(o["audits"] for o in out), "audited calls")
