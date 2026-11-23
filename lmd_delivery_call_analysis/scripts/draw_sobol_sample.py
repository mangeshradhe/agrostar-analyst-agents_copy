"""
Draws the 600-call Sobol sample of sales-call transcripts to read (plan: 03-signal_engine_goals_plan.md).

Six slices x 100 orders (FC / DVS x held / returned / clean). Each order must have a sales call WITH a transcript.
Within a slice, a scrambled Sobol sequence (seed 42) is mapped onto 5 features, each turned into an even 0..1 rank:
  state, product group, order value, partner (franchise) hold-rate, order age.
For each Sobol point the nearest not-yet-picked order (Euclidean in that 5-D rank space) is chosen, so the picks
spread across the whole feature space instead of clumping (this is a space-filling sample, not a random one).

Slice rules (order level, first match wins):  returned > held > clean
  FC  (SI*):    returned = any package ended returned;  held = any hold after pickup;  clean = all delivered, no hold, no return
  DVS (STORE_*): returned = ended returned or cancel requested;  held = any hold (before or after pickup);  clean = as FC
U* (B2B) and CI* (COCO) packages are excluded.

Usage: /usr/bin/python3 scripts/draw_sobol_sample.py     (local data only, no BigQuery)
"""
import collections
import datetime as dt
import json
import os

import numpy as np
from scipy.stats import qmc

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "output")
PER_SLICE, SEED = 100, 42


def load(n):
    with open(os.path.join(OUT, n), encoding="utf-8") as f:
        return json.load(f)


def seg_of(code):
    return "FC" if code.startswith("SI") else "DVS" if code.startswith("STORE") else None


def rank01(vals):
    """Even 0..1 rank of each value (ties share their average rank)."""
    a = np.asarray(vals, dtype=float)
    order = a.argsort(kind="stable")
    r = np.empty(len(a))
    r[order] = np.arange(len(a))
    for v in np.unique(a):          # average ties
        m = a == v
        r[m] = r[m].mean()
    return r / max(1, len(a) - 1)


def main():
    pk = [r for r in load("hold_baseline_packages.json") if seg_of(r["package_id"])]
    fr_of = {r["package_id"]: r["to_franchise_id"] for r in load("hold_baseline_partners.json")}
    sales = {r["order_id"]: r for r in load("lmd_sales_calls.json") if r.get("transcript")}
    geo = {r["order_id"]: r.get("state") for r in load("lmd_order_geo.json")}
    items = collections.defaultdict(lambda: collections.defaultdict(float))
    for i in load("lmd_order_items.json"):
        items[i["order_id"]][i["product_group"] or "Unmapped"] += i["total_price"] or 0
    as_of = dt.datetime.fromisoformat(load("extract_meta.json")["extracted_at_utc"])

    # partner hold rate (post-pickup holds per package), by franchise
    fa = collections.defaultdict(lambda: [0, 0])
    for r in pk:
        a = fa[fr_of.get(r["package_id"])]
        a[0] += r["holds_post_pickup"] + r["holds_pre_pickup"]
        a[1] += 1

    by_order = collections.defaultdict(list)
    for r in pk:
        by_order[r["order_id"]].append(r)

    cands = collections.defaultdict(list)
    for oid, pkgs in by_order.items():
        if oid not in sales:
            continue
        seg = seg_of(pkgs[0]["package_id"])
        ret = any(p["current_status"] in ("returned", "returned_by_lmd") for p in pkgs)
        canc = any(p["cancel_req"] > 0 for p in pkgs)
        held_post = any(p["holds_post_pickup"] > 0 for p in pkgs)
        held_any = any(p["holds_post_pickup"] + p["holds_pre_pickup"] > 0 for p in pkgs)
        clean = all(p["current_status"] == "delivered" and p["holds_post_pickup"] + p["holds_pre_pickup"] == 0
                    and p["return_events"] == 0 for p in pkgs)
        if seg == "FC":
            sl = "returned" if ret else "held" if held_post else "clean" if clean else None
        else:
            sl = "returned" if (ret or canc) else "held" if held_any else "clean" if clean else None
        if not sl:
            continue
        fr = fr_of.get(pkgs[0]["package_id"])
        fh = fa[fr][0] / max(1, fa[fr][1])
        groups = {g: v for g, v in items[oid].items() if g != "MKT"} or items[oid]
        top_group = max(groups, key=groups.get) if groups else "Unmapped"
        t0 = min((dt.datetime.fromisoformat(p["t_created"]) for p in pkgs if p["t_created"]), default=None)
        age = (as_of.replace(tzinfo=None) - t0.replace(tzinfo=None)).days if t0 else 0
        cands[(seg, sl)].append({
            "call_id": sales[oid]["call_id"], "order_id": oid, "segment": seg, "slice": sl,
            "state": geo.get(oid) or "Unknown", "product_group": top_group, "order_value": round(sum(items[oid].values()), 0),
            "partner_id": fr, "partner_hold_rate": round(fh, 2), "age_days": age,
            "packages": [p["package_id"] for p in pkgs]})

    sample, pools = [], {}
    for key in sorted(cands):
        pool = cands[key]
        pools["/".join(key)] = len(pool)
        n = len(pool)
        scode = collections.Counter(r["state"] for r in pool)
        gcode = collections.Counter(r["product_group"] for r in pool)
        feats = np.column_stack([
            rank01([scode[r["state"]] + sorted(scode).index(r["state"]) * 1e-4 for r in pool]),
            rank01([gcode[r["product_group"]] + sorted(gcode).index(r["product_group"]) * 1e-4 for r in pool]),
            rank01([r["order_value"] for r in pool]),
            rank01([r["partner_hold_rate"] for r in pool]),
            rank01([r["age_days"] for r in pool])])
        want = min(PER_SLICE, n)
        pts = qmc.Sobol(d=5, scramble=True, seed=SEED).random(128)
        taken = np.zeros(n, bool)
        for pt in pts:
            if taken.sum() >= want:
                break
            d = ((feats - pt) ** 2).sum(axis=1)
            d[taken] = np.inf
            j = int(d.argmin())
            taken[j] = True
            sample.append(pool[j])

    with open(os.path.join(OUT, "sobol_sample_600.json"), "w", encoding="utf-8") as f:
        json.dump({"seed": SEED, "per_slice": PER_SLICE, "pools": pools, "sample": sample}, f)
    print("pools:", pools)
    print("sample:", len(sample), collections.Counter((r["segment"], r["slice"]) for r in sample))
    for key in sorted(cands):
        pool, pick = cands[key], [r for r in sample if (r["segment"], r["slice"]) == key]
        for fld in ("state", "product_group"):
            a = collections.Counter(r[fld] for r in pool)
            b = collections.Counter(r[fld] for r in pick)
            print(key, fld, "pool distinct", len(a), "sample distinct", len(b), "| top sample:", b.most_common(3))


if __name__ == "__main__":
    main()
