"""
Build the 'Orders we lost that the farmer wanted' card data for the partner funnel dashboard.

Input:
  output/saved_orders/timelines.json  - full per-order timelines (build_saved_order_timelines.py)
  output/saved_orders/verdicts.txt    - Claude's hand verdict per order, after reading EVERY call on
                                        the order (not just the last one before the request)
  output/partner_funnel/partner_funnel_data.json (partner names, logins, groups)
Output:
  output/saved_orders/saved_orders.json  (spliced into the dashboard by render_partner_funnel.py)

Verdict codes:
  A  = farmer wanted delivery on every call that gave an answer; partner raised cancel/return anyway
  BD = farmer refused only after the partner's own delay or refusal
  B  = farmer said cancel / refused part of the order on some call (mixed)
  C  = not a real case (already received/paid, out of area, no stock, damaged, wrong number, payment dispute)
  D  = unclear (farmer kept postponing, short of money, or agent was at the door - possible refusal at handover)
Usage: python3 scripts/build_saved_orders.py
"""
import collections as C
import json
import os
from datetime import datetime as D

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(BASE, "output", "saved_orders")
P = lambda s: D.fromisoformat(str(s)[:19])

T = json.load(open(os.path.join(DIR, "timelines.json"), encoding="utf-8"))
PF = json.load(open(os.path.join(BASE, "output", "partner_funnel", "partner_funnel_data.json"), encoding="utf-8"))
fr = {(t, str(p["id"])): p for t in PF["types"] for p in PF["types"][t]["partners"]}
V = {}
for line in open(os.path.join(DIR, "verdicts.txt"), encoding="utf-8"):
    if line[:1].isdigit():
        i, code, note = line.rstrip("\n").split("|", 2)
        V[int(i)] = (code, note)
assert len(V) == len(T), f"{len(V)} verdicts for {len(T)} orders"

HAD_IT = ("already received", "already delivered", "confirmed received", "paid", "dropped at shop", "never received")


def gap_bucket(m):
    return "Within 5 min" if m <= 5 else "5–60 min" if m <= 60 else "1–3 hours" if m <= 180 else "3–6 hours" if m <= 360 else "Over 6 hours"


out = {"n_read": len(T), "n_calls": sum(sum(1 for x in o["timeline"] if x["what"] == "CALL") for o in T), "types": {}}
for typ in ("FC", "DVS"):
    idx = [i for i, o in enumerate(T) if o["type"] == typ]
    cats = C.Counter(V[i][0] for i in idx)
    had_it = [i for i in idx if V[i][0] == "C" and any(k in V[i][1].lower() for k in HAD_IT)]
    rows, gaps, hours, reasons, parts = [], C.Counter(), C.Counter(), C.Counter(), C.Counter()
    for i in idx:
        if V[i][0] != "A":
            continue
        o = T[i]
        fa = min(P(x) for x in o["flagged_request_at"])
        conf = [x for x in o["timeline"] if x["what"] == "CALL" and x["detail"].startswith("DELIVERY_CONFIRMED") and P(x["at"]) <= fa]
        after = False
        if conf:
            last = conf[-1]
        else:   # farmer's "deliver" call came after the request (partner raised it first)
            later = [x for x in o["timeline"] if x["what"] == "CALL" and x["detail"].startswith("DELIVERY_CONFIRMED")]
            last, after = (later[0] if later else None), True
        g = (fa - P(last["at"])).total_seconds() / 60 if last and not after else None
        reason = next((x["detail"].split('reason="')[1].rstrip('"') for x in o["timeline"]
                       if x["what"] == "STATUS" and P(x["at"]) == fa and 'reason="' in x["detail"]), "(none)")
        f = fr.get((typ, str(o["partner"])), {})
        p = f.get("login") or str(o["partner"])
        parts[p] += 1
        if g is not None:
            gaps[gap_bucket(g)] += 1
        h = fa.hour
        hours["Before noon" if h < 12 else "12–4 pm" if h < 16 else "4–7 pm" if h < 19 else "After 7 pm"] += 1
        reasons[reason.strip().capitalize()] += 1
        dispatched = min(P(x["at"]) for x in o["timeline"] if x["detail"].startswith("in_transit"))
        rows.append({"order": o["order_id"], "partner": p, "partner_name": f.get("name") or "", "group": f.get("group") or "Too few orders",
                     "requested": fa.strftime("%d %b %H:%M"), "requested_iso": fa.isoformat(), "reason": reason,
                     "gap_min": round(g) if g is not None else None,
                     "days_after_dispatch": round((fa - dispatched).total_seconds() / 86400, 1),
                     "deliver_calls": len(conf),
                     "call_said": last["detail"].split(" :: ", 1)[-1] if last else "",
                     "call_at": (P(last["at"]).strftime("%d %b %H:%M") + (" (after the request)" if after else "")) if last else "",
                     "note": V[i][1]})
    rows.sort(key=lambda r: r["requested_iso"])
    out["types"][typ] = {
        "flagged": len(idx), "cats": dict(cats), "had_it": len(had_it),
        "had_it_orders": [{"order": T[i]["order_id"], "note": V[i][1]} for i in had_it],
        "gaps": dict(gaps), "hours": dict(hours), "reasons": reasons.most_common(),
        "partners": parts.most_common(), "rows": rows,
        "groups": dict(C.Counter(r["group"] for r in rows))}
json.dump(out, open(os.path.join(DIR, "saved_orders.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for t, d in out["types"].items():
    print(t, d["flagged"], d["cats"], "partners", len(d["partners"]), "had_it", d["had_it"])
