"""
Builds output/lmd_goals_data.json for the dashboard's "Goals" tab (the 4 things to reduce: return/cancel %,
HOLD %, delivery TAT, pickup time) -- FC and DVS kept as separate baselines.

Inputs (all local, no BigQuery):
  output/hold_baseline_packages.json  <- sql/hold_baseline.sql (per-package status timing + hold/return counts)
  output/hold_baseline_partners.json  <- package -> to_franchise_id
  output/lmd_franchise_names.json     <- delivery_franchise.user_info_id = delivery_userinformation.username
  output/lmd_calls_data.json          <- call audits (reasons)

FC  = package code starts 'SI'.  DVS = starts 'STORE_'.  U* (B2B orders), CI* (COCO orders), RP, RR are excluded.
Usage: /usr/bin/python3 scripts/build_goals_data.py
"""
import collections
import datetime as dt
import json
import os
import statistics as st

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "output")
P = dt.datetime.fromisoformat


def load(name):
    with open(os.path.join(OUT, name), encoding="utf-8") as f:
        return json.load(f)


def seg_of(code):
    if code.startswith("SI"):
        return "FC"
    if code.startswith("STORE"):
        return "DVS"
    return None   # U* = B2B orders, CI* = COCO orders, RP/RR = other: excluded from both baselines


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def hours(r, a, b):
    if r[a] and r[b] and P(r[b]) > P(r[a]):
        return (P(r[b]) - P(r[a])).total_seconds() / 3600
    return None


def quant(xs, q):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))], 0) if xs else None


def main():
    pk = load("hold_baseline_packages.json")
    fr_of = {r["package_id"]: r["to_franchise_id"] for r in load("hold_baseline_partners.json")}
    names = {r["franchise_id"]: r for r in load("lmd_franchise_names.json")}
    calls = load("lmd_calls_data.json")
    # login names the user gave as "active" on 2026-10-06 (anyone not in this list is shown as inactive)
    with open(os.path.join(OUT, "lmd_active_franchises_2026-10-06.txt"), encoding="utf-8") as f:
        lines = [l.split() for l in f.read().strip().splitlines()]
    # one line per state, in this order (matches the list the user pasted)
    states = ["Gujarat", "Madhya Pradesh", "Maharashtra", "Rajasthan", "Uttar Pradesh"]
    state_of = {u: st for st, us in zip(states, lines) for u in us}
    active_users = set(state_of)

    # Inactive partners are not in the user's list, so give them a state from where their orders were shipped:
    # the most common shipping-address state over the orders they handled (needs lmd_order_geo.json).
    geo = {r["order_id"]: r.get("state") for r in load("lmd_order_geo.json") if r.get("state")}
    order_of = {r["package_id"]: r["order_id"] for r in pk}
    votes = collections.defaultdict(collections.Counter)
    for pid, fid in fr_of.items():
        stt = geo.get(order_of.get(pid))
        if stt:
            votes[fid][stt.strip().title()] += 1
    derived_state = {fid: c.most_common(1)[0][0] for fid, c in votes.items()}

    # Most partners have no state in delivery_address, but delivery_franchise -> address gives a district
    # (output/lmd_franchise_district.txt, from BigQuery 2026-10-06). Map district -> state using order addresses,
    # plus hand fixes for misspelt districts.
    dist_votes = collections.defaultdict(collections.Counter)
    for r in load("lmd_order_geo.json"):
        if r.get("district") and r.get("state"):
            dist_votes[r["district"].strip().lower()][r["state"].strip().title()] += 1
    dist_state = {k: v.most_common(1)[0][0] for k, v in dist_votes.items()}
    dist_state.update({"panchmahal": "Gujarat", "panchmahals": "Gujarat", "ahmadnagar": "Maharashtra", "gandhi nagar": "Gujarat",
                       "gangapur city": "Rajasthan", "banaskhantha": "Gujarat", "banaskantha": "Gujarat", "jalor": "Rajasthan",
                       "chnadrapur": "Maharashtra", "yawatmal": "Maharashtra", "up": "Uttar Pradesh", "kutch": "Gujarat",
                       "bulandshahar": "Uttar Pradesh", "pilibhit": "Uttar Pradesh", "aravali": "Gujarat",
                       "chhota udepur": "Gujarat", "buldhan": "Maharashtra", "narsinghgarh": "Madhya Pradesh"})
    with open(os.path.join(OUT, "lmd_franchise_district.txt"), encoding="utf-8") as fh:
        for ln in fh:
            i, d = ln.rstrip("\n").split(" ", 1)
            if int(i) not in derived_state or True:
                if dist_state.get(d.strip().lower()):
                    derived_state[int(i)] = dist_state[d.strip().lower()]

    calls_by_pkg = collections.defaultdict(list)
    for c in calls:
        calls_by_pkg[c["package_id"]].append(c)

    out = {"active_as_of": "06-10-2026", "as_of": load("extract_meta.json")["extracted_at_utc"], "window": "packages updated since 2026-08-01", "seg": {}}

    for seg in ("FC", "DVS"):
        rows = [r for r in pk if seg_of(r["package_id"]) == seg]
        for r in rows:
            r["f"] = fr_of.get(r["package_id"])
            r["ncalls"] = len(calls_by_pkg.get(r["package_id"], []))
        n = len(rows)
        picked = [r for r in rows if r["t_verified"]]
        delivered = [r for r in rows if r["t_delivered"]]
        pick_h = [h for r in rows if (h := hours(r, "t_in_transit", "t_verified")) is not None]
        tat_h = [h for r in rows if (h := hours(r, "t_created", "t_delivered")) is not None]
        v2d = [h for r in rows if (h := hours(r, "t_verified", "t_delivered")) is not None]
        tat_held = [h for r in delivered if r["holds_post_pickup"] > 0 and (h := hours(r, "t_created", "t_delivered")) is not None]
        tat_clean = [h for r in delivered if r["holds_post_pickup"] == 0 and r["holds_pre_pickup"] == 0 and (h := hours(r, "t_created", "t_delivered")) is not None]
        called = [r for r in rows if r["ncalls"]]
        uncalled = [r for r in rows if not r["ncalls"]]

        def hold_rate(v):
            p = [r for r in v if r["t_verified"]]
            return pct(sum(r["holds_post_pickup"] > 0 for r in p), len(p))

        scalls = [c for c in calls if seg_of(c["package_id"]) == seg]

        def mix(outcome):
            v = [c for c in scalls if c["call_outcome"] == outcome]
            rc = collections.Counter(c["reason_category_known"] for c in v)
            who = collections.Counter(c["action_initiated_by"] for c in v)
            return {"n": len(v), "reasons": rc.most_common(8), "by": who.most_common(3)}

        # ---- partner table ----
        agg = collections.defaultdict(lambda: {"pkgs": 0, "picked": 0, "hold_ev": 0, "held_pk": 0, "ret": 0, "calls": 0,
                                               "pick_h": [], "reasons": collections.Counter(), "lmd_hold_calls": 0})
        for r in rows:
            a = agg[r["f"]]
            a["pkgs"] += 1
            a["picked"] += bool(r["t_verified"])
            a["hold_ev"] += r["holds_post_pickup"]
            a["held_pk"] += r["holds_post_pickup"] > 0
            a["ret"] += r["return_events"] > 0
            a["calls"] += r["ncalls"]
            h = hours(r, "t_in_transit", "t_verified")
            if h is not None:
                a["pick_h"].append(h)
            for c in calls_by_pkg.get(r["package_id"], []):
                if c["call_outcome"] in ("DELIVERY_ON_HOLD", "DELIVERY_CANCELLED"):
                    a["reasons"][c["reason_category_known"]] += 1
                    if c["action_initiated_by"] == "LMD_AGENT":
                        a["lmd_hold_calls"] += 1

        def row_of(f, a):
            nm = names.get(f, {})
            return {"id": f, "name": (nm.get("name") or nm.get("username") or "unknown").strip(), "active": nm.get("username") in active_users, "state": state_of.get(nm.get("username")) or derived_state.get(f), "state_from_orders": nm.get("username") not in state_of and f in derived_state,
                    "pkgs": a["pkgs"], "hold_ev": a["hold_ev"], "hold_per_pkg": round(a["hold_ev"] / a["pkgs"], 2),
                    "hold_pct": pct(a["held_pk"], a["picked"]), "ret_pct": pct(a["ret"], a["pkgs"]), "ret_n": a["ret"],
                    "calls": a["calls"], "lmd_hold_calls": a["lmd_hold_calls"],
                    "pick_med_h": round(st.median(a["pick_h"]), 0) if a["pick_h"] else None,
                    "top_reason": a["reasons"].most_common(1)[0][0] if a["reasons"] else None}

        def pareto(key):
            tot = sum(a[key] for a in agg.values())
            order = sorted(agg.items(), key=lambda x: -x[1][key])
            cum, k50, k80 = 0, None, None
            for i, (_, a) in enumerate(order, 1):
                cum += a[key]
                if k50 is None and cum >= 0.5 * tot:
                    k50 = i
                if k80 is None and cum >= 0.8 * tot:
                    k80 = i
                    break
            return {"total": tot, "partners": len(agg), "k50": k50, "k80": k80,
                    "top": [row_of(f, a) for f, a in order[:25]]}

        slow = [(f, a) for f, a in agg.items() if len(a["pick_h"]) >= 30]
        slow.sort(key=lambda x: -st.median(x[1]["pick_h"]))

        out["seg"][seg] = {
            "kpi": {
                "pkgs": n, "reach_verified": pct(len(picked), n),
                "pre_hold": pct(sum(r["holds_pre_pickup"] > 0 for r in rows), n),
                "post_hold": pct(sum(r["holds_post_pickup"] > 0 for r in picked), len(picked)),
                "post_hold_uncalled": hold_rate(uncalled), "post_hold_called": hold_rate(called),
                "ret_activity": pct(sum(r["return_events"] > 0 for r in rows), n),
                "cancel_req": pct(sum(r["cancel_req"] > 0 for r in rows), n),
                "delivered": pct(sum(r["current_status"] == "delivered" for r in rows), n),
                "returned": pct(sum(r["current_status"] in ("returned", "returned_by_lmd") for r in rows), n),
                "pick_med": quant(pick_h, 0.5), "pick_p90": quant(pick_h, 0.9),
                "tat_med": quant(tat_h, 0.5), "tat_p90": quant(tat_h, 0.9), "v2d_med": quant(v2d, 0.5),
                "tat_held_med": quant(tat_held, 0.5), "tat_clean_med": quant(tat_clean, 0.5),
                "tat_held_n": len(tat_held), "tat_clean_n": len(tat_clean),
                "deliv_held_pct": pct(sum(r["holds_post_pickup"] > 0 or r["holds_pre_pickup"] > 0 for r in delivered), len(delivered)),
            },
            "calls": {"n": len(scalls), "pkgs_called": len(called), "orders_called": len({c["order_id"] for c in scalls}),
                      "hold": mix("DELIVERY_ON_HOLD"), "cancel": mix("DELIVERY_CANCELLED"), "follow": mix("FOLLOW_UP_REQUIRED"),
                      "confirmed": mix("DELIVERY_CONFIRMED")["n"]},
            "pareto_hold": pareto("hold_ev"),
            "pareto_ret": pareto("ret"),
            "slow_pickup": [dict(row_of(f, a)) for f, a in slow[:25]],
            "pickup_bands": [[lab, sum(lo <= h < hi for h in pick_h)] for lab, lo, hi in
                             (("<24h", 0, 24), ("24-48h", 24, 48), ("48-72h", 48, 72), ("72-120h", 72, 120), ("120h+", 120, 1e9))],
        }

    sr = os.path.join(OUT, "lmd_sales_reads_data.json")   # built by build_sales_reads_data.py
    if os.path.exists(sr):
        out["sales"] = load("lmd_sales_reads_data.json")
    if os.path.exists(os.path.join(OUT, "lmd_targets_data.json")):   # built by build_targets_data.py (needs the goals json first)
        out["targets"] = load("lmd_targets_data.json")
    with open(os.path.join(OUT, "lmd_goals_data.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    for s, d in out["seg"].items():
        print(s, d["kpi"], d["calls"]["n"], "calls")


if __name__ == "__main__":
    main()
