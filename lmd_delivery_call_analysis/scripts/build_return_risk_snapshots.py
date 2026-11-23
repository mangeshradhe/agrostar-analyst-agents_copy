"""
Return-risk replay: one row per (order, IST day) while the order is still ACTIVE (not yet delivered, not yet in the
return flow), holding only what was known at the END of that day (23:59:59 IST wall-clock, as stored), plus the
order's final outcome. Used to test whether a return can be predicted before it happens.

Active   = before the first `delivered` or first return-flow status (process_for_return, return_in_transit,
           return_manifest_created, returned, returned_by_lmd, archive) on any package of the order.
           Open return_requested / cancellation_requested are still active (they can be rejected).
Outcome  = delivered (any package's current status is delivered) / returned (none delivered, all packages ended in
           the return flow or archive) / open (left out).
Clock    = 15-day rule in lmd_service_v2: first in_transit for STORE_ packages, else first verified.
Calls    = audited calls (lmd_call_audits), Saathi numbers removed, timed by the linked call-log end or the S3
           recording time. The call log (unanswered dials) is NOT used: it stops on 1 Nov, so features built on it
           could not be used on live orders.
Partner  = to_franchise_id of the order's first package; its return rate counts only orders that ended BEFORE the
           snapshot day (from this folder and any --history folders), smoothed toward the overall rate.

Reads output/<dir>/{packages,history,audits,recording_times?,cancellation_requests,order_extras}.json
Writes output/return_risk/<dir>_snapshots.csv
Usage: /usr/bin/python3 scripts/build_return_risk_snapshots.py [--dir partner_funnel] [--history dirA,dirB]
"""
import collections as C
import csv
import json
import os
import sys
from datetime import datetime as D, timedelta as T, timezone, time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARG = lambda n, d: sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d
DIR = ARG("--dir", "partner_funnel")
HIST = [h for h in ARG("--history", "").split(",") if h]
OUT = os.path.join(BASE, "output", "return_risk")
os.makedirs(OUT, exist_ok=True)
RET = {"process_for_return", "return_in_transit", "return_manifest_created", "returned", "returned_by_lmd", "archive"}
HOLD_KIND = [("wants later", "later"), ("not contactable", "not_contactable"), ("money", "no_money"),
             ("not available", "not_home"), ("inventory", "inventory"), ("partner", "partner_issue"),
             ("not want", "not_want"), ("late", "late"), ("area", "wrong_area")]
REASONS = ["NO_MONEY", "LATE_DELIVERY", "FARMER_DENIES_ORDERING", "PRODUCT_NOT_REQUIRED", "ADDRESS_ISSUE",
           "PRICING_CONCERN", "INVENTORY_UNAVAILABLE", "LMD_UNABLE_TO_SERVICE", "FARMER_UNAVAILABLE",
           "DELIVERY_TIMING_ISSUE", "WRONG_PRODUCT", "PAYMENT_ISSUE"]


def P(s):
    return D.fromisoformat(str(s)[:19]) if s else None


def load(d, name, default=None):
    p = os.path.join(BASE, "output", d, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def hold_kind(reason):
    r = (reason or "").lower()
    return next((k for s, k in HOLD_KIND if s in r), "other" if r else "none")


def build_orders(d):
    """Order assembly shared by the snapshot folder and the partner-history folders."""
    pk = load(d, "packages.json")
    p2o = {p["package_id"]: p["order_id"] for p in pk}
    orders = C.defaultdict(lambda: {"pkgs": [], "ev": [], "calls": [], "creq": []})
    for p in pk:
        orders[p["order_id"]]["pkgs"].append(p)
    for h in load(d, "history.json"):
        if h["package_id"] in p2o:
            orders[p2o[h["package_id"]]]["ev"].append((P(h["created_on"]), h["delivery_status"], h["platform"],
                                                       h.get("reason"), h["package_id"]))
    for o in orders.values():
        o["ev"].sort(key=lambda e: e[0])
        ps = o["pkgs"]
        o["type"] = "DVS" if any(p["pkg_type"] == "DVS" for p in ps) else "FC"
        o["partner"] = ps[0]["to_franchise_id"]
        o["state"] = ps[0]["state"] or ""
        cur = [p["current_status"] for p in ps]
        o["outcome"] = ("delivered" if "delivered" in cur else
                        "returned" if all(c in RET for c in cur) else "open")
        dl = next((e[0] for e in o["ev"] if e[1] == "delivered"), None)
        rt = next((e[0] for e in o["ev"] if e[1] in RET), None)
        o["end"] = min([x for x in (dl, rt) if x], default=None)
        o["dispatched"] = min((P(p["dispatched_at"]) for p in ps), default=None)
    return orders, p2o


orders, p2o = build_orders(DIR)
rect = load(DIR, "recording_times.json", {})
for a in load(DIR, "audits.json"):
    if a["package_id"] in p2o and not a["to_saathi"]:
        t = P(a["call_end"]) or P(rect.get(a["call_id"]))
        if t:
            orders[p2o[a["package_id"]]]["calls"].append((t, a))
for r in load(DIR, "cancellation_requests.json", []):
    if r["package_id"] in p2o and r["h_created"]:
        orders[p2o[r["package_id"]]]["creq"].append((P(r["h_created"]), r["h_status"]))
extras = {x["order_id"]: x for x in load(DIR, "order_extras.json", [])}
for o in orders.values():
    o["calls"].sort(key=lambda c: c[0])
    o["creq"].sort()

# Partner history: (end time, returned?) for every finished order, this folder + history folders.
phist = C.defaultdict(list)
for d in [DIR] + HIST:
    src = orders if d == DIR else build_orders(d)[0]
    for o in src.values():
        if o["outcome"] != "open" and o["end"]:
            phist[o["partner"]].append((o["end"], o["outcome"] == "returned"))
for v in phist.values():
    v.sort()
all_done = [x for v in phist.values() for x in v]
GLOBAL = sum(r for _, r in all_done) / max(1, len(all_done))
K = 10


def partner_rate(pid, before):
    h = [r for t, r in phist.get(pid, []) if t < before]
    return len(h), (sum(h) + K * GLOBAL) / (len(h) + K)


def ist_date(ms):
    return (D.fromtimestamp(ms / 1000, timezone.utc) + T(hours=5, minutes=30)).date() if ms else None


rows = []
for oid, o in orders.items():
    if o["outcome"] == "open" or not o["dispatched"] or not o["end"]:
        continue
    x = extras.get(oid, {})
    items = x.get("items") or []
    groups = sorted({i["grp"] for i in items if i.get("grp") and i["grp"] != "MKT"})
    committed = ist_date(x.get("committed_ms"))
    created = P(x.get("created_on"))
    store = any(p["package_id"].startswith("STORE_") for p in o["pkgs"])
    clock = next((e[0] for e in o["ev"] if e[1] == ("in_transit" if store else "verified")), None)
    day = o["dispatched"].date()
    while True:
        t = D.combine(day, time(23, 59, 59))
        if t >= o["end"]:
            break
        ev = [e for e in o["ev"] if e[0] <= t]
        app = [e for e in ev if e[2] == "APP"]
        holds = [e for e in app if e[1] == "hold"]
        calls = [c for c in o["calls"] if c[0] <= t]
        A = [c[1] for c in calls]
        conf = [c for c in calls if c[1]["call_outcome"] == "DELIVERY_CONFIRMED"]
        talk = [c for c in calls if c[1]["call_outcome"] not in ("FOLLOW_UP_REQUIRED", "NOT_ENOUGH_DATA")]
        last = calls[-1][1] if calls else None
        kinds = [hold_kind(h[3]) for h in holds]
        hold_after_yes = sum(1 for h in holds if any(0 <= (h[0] - c[0]).total_seconds() <= 6 * 3600 for c in conf))
        nc_after_talk = sum(1 for h, k in zip(holds, kinds)
                            if k == "not_contactable" and any(0 <= (h[0] - c[0]).total_seconds() <= 24 * 3600 for c in talk))
        last_status = ev[-1][1] if ev else ""
        req_open = any(e[1] in ("return_requested", "cancellation_requested") for e in ev[-1:])
        creq = [c for c in o["creq"] if c[0] <= t]
        if creq and creq[-1][1] in ("requested", "draft"):
            req_open = True
        n_p, p_rate = partner_rate(o["partner"], D.combine(day, time.min))
        cd = clock.date() if clock and clock <= t else None
        row = {
            "order_id": oid, "snap_date": day.isoformat(), "type": o["type"], "partner": o["partner"],
            "state": o["state"], "y_returned": int(o["outcome"] == "returned"),
            "days_to_end": (o["end"].date() - day).days,
            # order
            "order_value": x.get("grand_total") or 0, "cod": int(bool(x.get("cod"))),
            "online_paid": int((x.get("online_paid_amount") or 0) > 0), "n_lines": len(items),
            "groups": "|".join(groups),
            "committed_gap": (committed - created.date()).days if committed and created else "",
            "days_past_committed": (day - committed).days if committed else "",
            # clock + status trail
            "days_since_dispatch": (day - o["dispatched"].date()).days,
            "verified": int(cd is not None), "days_on_clock": (day - cd).days if cd else "",
            "n_holds": len(holds), "on_hold_now": int(last_status == "hold"),
            "n_hold_kinds": len(set(kinds)), "hold_after_yes": hold_after_yes, "nc_hold_after_talk": nc_after_talk,
            "hold_by_saathi": int(any(e[1] == "hold_by_saathi" for e in ev)),
            "request_open": int(req_open),
            "any_return_request": int(any(e[1] in ("return_requested", "cancellation_requested") for e in ev) or bool(creq)),
            # calls
            "n_calls": len(calls), "n_talk": len(talk), "n_confirm": len(conf),
            "n_farmer_hold": sum(1 for a in A if a["call_outcome"] == "DELIVERY_ON_HOLD" and a["action_initiated_by"] == "FARMER"),
            "n_lmd_hold": sum(1 for a in A if a["call_outcome"] == "DELIVERY_ON_HOLD" and a["action_initiated_by"] == "LMD_AGENT"),
            "n_farmer_cancel": sum(1 for a in A if a["call_outcome"] == "DELIVERY_CANCELLED" and a["action_initiated_by"] == "FARMER"),
            "n_lmd_cancel": sum(1 for a in A if a["call_outcome"] == "DELIVERY_CANCELLED" and a["action_initiated_by"] == "LMD_AGENT"),
            "last_outcome": f'{last["call_outcome"]}/{last["action_initiated_by"]}' if last else "NO_CALL",
            "hours_since_call": round((t - calls[-1][0]).total_seconds() / 3600, 1) if calls else "",
            "hours_since_confirm": round((t - conf[-1][0]).total_seconds() / 3600, 1) if conf else "",
            "silence_after_yes": int(bool(conf) and conf[-1] is calls[-1] and (t - conf[-1][0]).total_seconds() > 48 * 3600),
            "conflict": int(any(a["conflict"] == "YES" for a in A)),
            "negative": int(any(a["sentiment"] == "NEGATIVE" for a in A)),
            "willing_no": int(any(a["willing"] == "NO" for a in A)),
            "partner_n": n_p, "partner_rate": round(p_rate, 4),
        }
        for k in [k for _, k in HOLD_KIND] + ["other"]:
            row[f"hold_{k}"] = kinds.count(k)
        row["last_hold"] = kinds[-1] if kinds else "none"
        for r in REASONS:
            row[f"r_{r.lower()}"] = sum(1 for a in A if a["reason"] == r)
        rows.append(row)
        day += T(days=1)

out = os.path.join(OUT, f"{DIR}_snapshots.csv")
with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
n_orders = len({r["order_id"] for r in rows})
ret = len({r["order_id"] for r in rows if r["y_returned"]})
print(f"{len(rows):,} snapshots; {n_orders:,} orders ({ret:,} returned, {100 * ret / n_orders:.1f}%); "
      f"overall partner return rate {GLOBAL:.3f}; -> {out}")
