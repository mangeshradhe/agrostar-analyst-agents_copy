"""
Can a return be predicted while the order is still active? Reads output/return_risk/<dir>_snapshots.csv.

1. Single signs, order level: for each yes/no sign, the share of orders that ended returned among orders where the sign
   showed up on any active day vs. orders where it never did.
2. Score: logistic regression + gradient boosting on the snapshot rows. Trained on orders dispatched up to --split,
   tested on orders dispatched after it (never on the same orders). Two versions: ALL signs, and EARLY = only rows
   before any return/cancel request was raised (the part that is really preventable).
3. Order-level hit rate on the test half: an order is "flagged" the first day its score >= threshold; for flagged
   orders, how many ended returned (precision), what share of all returns were flagged (recall), and how many days
   before the return the flag came.
Writes output/return_risk/<dir>_report.txt and <dir>_model.json (coefficients, for reuse on live orders).
With --test <dir2>: train on ALL of --dir and test on <dir2> (a later month), instead of the date split.
Usage: /usr/bin/python3 scripts/analyze_return_risk.py [--dir partner_funnel] [--split 2026-10-16] [--test return_risk_nov]
"""
import collections as C
import csv
import json
import os
import sys

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARG = lambda n, d: sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d
DIR, SPLIT, TEST = ARG("--dir", "partner_funnel"), ARG("--split", "2026-10-16"), ARG("--test", "")
OUT = os.path.join(BASE, "output", "return_risk")
rows = list(csv.DictReader(open(os.path.join(OUT, f"{DIR}_snapshots.csv"), encoding="utf-8")))
n_train_file = len(rows)
if TEST:
    rows += list(csv.DictReader(open(os.path.join(OUT, f"{TEST}_snapshots.csv"), encoding="utf-8")))
TAG = f"{DIR}_on_{TEST}" if TEST else DIR
lines = []
say = lambda s="": (print(s), lines.append(s))

NUM = ["order_value", "cod", "online_paid", "n_lines", "committed_gap", "days_past_committed", "days_since_dispatch",
       "verified", "days_on_clock", "n_holds", "on_hold_now", "n_hold_kinds", "hold_after_yes", "nc_hold_after_talk",
       "hold_by_saathi", "request_open", "any_return_request", "n_calls", "n_talk", "n_confirm", "n_farmer_hold",
       "n_lmd_hold", "n_farmer_cancel", "n_lmd_cancel", "hours_since_call", "hours_since_confirm", "silence_after_yes",
       "conflict", "negative", "willing_no", "partner_n", "partner_rate"]
NUM += [k for k in rows[0] if k.startswith("hold_") and k not in NUM and k != "hold_by_saathi"]
NUM += [k for k in rows[0] if k.startswith("r_")]
CAT = ["type", "last_outcome", "last_hold"]
grp_count = C.Counter(g for r in rows for g in r["groups"].split("|") if g)
GROUPS = [g for g, n in grp_count.most_common(25)]


def num(v):
    return float(v) if v not in ("", None) else np.nan


# first dispatch day per order = first snapshot day
first_day = {}
for r in rows:
    first_day[r["order_id"]] = min(first_day.get(r["order_id"], r["snap_date"]), r["snap_date"])

# ---------- 1. single signs, order level ----------
orders = C.defaultdict(list)
for r in rows:
    orders[r["order_id"]].append(r)
y_order = {o: int(rs[0]["y_returned"]) for o, rs in orders.items()}
base = sum(y_order.values()) / len(y_order)
say(f"Orders: {len(y_order):,}  returned: {sum(y_order.values()):,} ({100 * base:.1f}%)  snapshots: {len(rows):,}")
for t in ("FC", "DVS"):
    ys = [y_order[o] for o, rs in orders.items() if rs[0]["type"] == t]
    say(f"  {t}: {len(ys):,} orders, {100 * sum(ys) / len(ys):.1f}% returned")
say()
say("1. SINGLE SIGNS (order level: sign seen on any active day before the order ended)")
say(f"{'sign':34} {'orders with':>11} {'returned':>9} {'without':>9} {'returned':>9} {'lift':>6}")
signs = {
    "hold after a yes (<=6h)": lambda r: num(r["hold_after_yes"]) > 0,
    "'not contactable' hold after talk": lambda r: num(r["nc_hold_after_talk"]) > 0,
    "silence >48h after a yes": lambda r: num(r["silence_after_yes"]) > 0,
    "2+ holds": lambda r: num(r["n_holds"]) >= 2,
    "3+ holds": lambda r: num(r["n_holds"]) >= 3,
    "2+ different hold reasons": lambda r: num(r["n_hold_kinds"]) >= 2,
    "hold: not contactable": lambda r: num(r["hold_not_contactable"]) > 0,
    "hold: no money": lambda r: num(r["hold_no_money"]) > 0,
    "hold: wants later": lambda r: num(r["hold_later"]) > 0,
    "hold: not at home": lambda r: num(r["hold_not_home"]) > 0,
    "hold: partner issue": lambda r: num(r["hold_partner_issue"]) > 0,
    "hold: inventory": lambda r: num(r["hold_inventory"]) > 0,
    "past committed date": lambda r: num(r["days_past_committed"]) > 0,
    "3+ days past committed date": lambda r: num(r["days_past_committed"]) >= 3,
    "7+ days on the 15-day clock": lambda r: num(r["days_on_clock"]) >= 7,
    "11+ days on the 15-day clock": lambda r: num(r["days_on_clock"]) >= 11,
    "no audited call by day 2": lambda r: num(r["days_since_dispatch"]) >= 2 and num(r["n_calls"]) == 0,
    "farmer confirmed on a call": lambda r: num(r["n_confirm"]) > 0,
    "farmer asked to hold on a call": lambda r: num(r["n_farmer_hold"]) > 0,
    "LMD partner asked to hold": lambda r: num(r["n_lmd_hold"]) > 0,
    "farmer said cancel on a call": lambda r: num(r["n_farmer_cancel"]) > 0,
    "LMD partner said cancel on a call": lambda r: num(r["n_lmd_cancel"]) > 0,
    "call: no money": lambda r: num(r["r_no_money"]) > 0,
    "call: late delivery complaint": lambda r: num(r["r_late_delivery"]) > 0,
    "call: farmer denies ordering": lambda r: num(r["r_farmer_denies_ordering"]) > 0,
    "call: product not required": lambda r: num(r["r_product_not_required"]) > 0,
    "call: farmer unavailable": lambda r: num(r["r_farmer_unavailable"]) > 0,
    "call: conflict": lambda r: num(r["conflict"]) > 0,
    "call: willing = NO": lambda r: num(r["willing_no"]) > 0,
    "return/cancel request raised": lambda r: num(r["any_return_request"]) > 0,
    "COD order": lambda r: num(r["cod"]) > 0,
    "partner return rate >= 40%": lambda r: num(r["partner_rate"]) >= 0.40,
    "partner return rate < 15%": lambda r: num(r["partner_rate"]) < 0.15,
}
sign_tab = []
for name, f in signs.items():
    on = {o for o, rs in orders.items() if any(f(r) for r in rs)}
    off = set(orders) - on
    if not on or not off:
        continue
    a = sum(y_order[o] for o in on) / len(on)
    b = sum(y_order[o] for o in off) / len(off)
    sign_tab.append((a / base, name, len(on), a, len(off), b))
for lift, name, n_on, a, n_off, b in sorted(sign_tab, reverse=True):
    say(f"{name:34} {n_on:11,} {100 * a:8.1f}% {n_off:9,} {100 * b:8.1f}% {lift:6.2f}")

# ---------- 2. score ----------
cat_vals = {c: sorted({r[c] for r in rows}) for c in CAT}
FEAT = NUM + [f"{c}={v}" for c in CAT for v in cat_vals[c]] + [f"grp={g}" for g in GROUPS]


def vec(r):
    v = [num(r[k]) for k in NUM]
    v += [1.0 if r[c] == val else 0.0 for c in CAT for val in cat_vals[c]]
    gs = set(r["groups"].split("|"))
    v += [1.0 if g in gs else 0.0 for g in GROUPS]
    return v


X = np.array([vec(r) for r in rows], dtype=float)
y = np.array([int(r["y_returned"]) for r in rows])
train = (np.arange(len(rows)) < n_train_file) if TEST else np.array([first_day[r["order_id"]] < SPLIT for r in rows])
early = np.array([r["any_return_request"] == "0" for r in rows])
say()
say(f"2. SCORE  train = all of {DIR}, test = {TEST} (a later month)" if TEST else
    f"2. SCORE  train = orders dispatched before {SPLIT}, test = orders dispatched from {SPLIT} (different orders)")
med = np.nan_to_num(np.nanmedian(X[train], axis=0))   # all-empty column -> 0
Xf = np.where(np.isnan(X), med, X)
mu, sd = Xf[train].mean(0), Xf[train].std(0) + 1e-9
Xs = (Xf - mu) / sd
results = {}
for label, mask in (("ALL rows", np.ones(len(y), bool)), ("EARLY rows (no request yet)", early)):
    tr, te = train & mask, ~train & mask
    lr = LogisticRegression(max_iter=2000, C=0.5).fit(Xs[tr], y[tr])
    gb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
                                        l2_regularization=1.0, random_state=0).fit(X[tr], y[tr])
    p_lr, p_gb = lr.predict_proba(Xs[te])[:, 1], gb.predict_proba(X[te])[:, 1]
    say(f"  {label}: train {tr.sum():,} rows, test {te.sum():,} rows, test return rate {100 * y[te].mean():.1f}%")
    say(f"    AUC (snapshot)  logistic {roc_auc_score(y[te], p_lr):.3f}   boosting {roc_auc_score(y[te], p_gb):.3f}")
    results[label] = (te, p_lr, p_gb, lr)

# ---------- 3. order-level flags on the test half (EARLY rows, boosting) ----------
te, p_lr, p_gb, lr = results["EARLY rows (no request yet)"]
idx = np.where(te)[0]
say()
say("3. ORDER-LEVEL FLAGS on test orders, EARLY rows only, boosting score")
say("   flagged = score crossed the threshold on some day before any request; lead = days from flag to the order's end")
say(f"{'threshold':>9} {'flagged':>8} {'of which returned':>18} {'precision':>9} {'returns caught':>15} {'recall':>7} {'median lead':>11}")
test_orders = {rows[i]["order_id"] for i in idx}
n_ret_test = sum(y_order[o] for o in test_orders)
for th in (0.5, 0.6, 0.7, 0.8, 0.9):
    first = {}
    for i, p in zip(idx, p_gb):
        if p >= th:
            o = rows[i]["order_id"]
            if o not in first or rows[i]["snap_date"] < rows[first[o]]["snap_date"]:
                first[o] = i
    hit = [o for o in first if y_order[o]]
    leads = sorted(int(rows[first[o]]["days_to_end"]) for o in hit)
    prec = len(hit) / max(1, len(first))
    say(f"{th:9.1f} {len(first):8,} {len(hit):18,} {100 * prec:8.1f}% {len(hit):15,} {100 * len(hit) / max(1, n_ret_test):6.1f}% "
        f"{(leads[len(leads) // 2] if leads else 0):11}")
say(f"   test orders: {len(test_orders):,}, of which returned: {n_ret_test:,}")
for t in ("FC", "DVS"):
    m = np.array([rows[i]["type"] == t for i in idx])
    if m.any() and len(set(y[idx][m])) > 1:
        say(f"   {t}: snapshot AUC boosting {roc_auc_score(y[idx][m], p_gb[m]):.3f}")
# prepaid orders almost never return, so they flatter the AUC; the fair test is COD orders only
m = np.array([rows[i]["cod"] == "1" for i in idx])
say(f"   COD orders only: snapshot AUC boosting {roc_auc_score(y[idx][m], p_gb[m]):.3f}, "
    f"COD test return rate {100 * np.mean([y_order[o] for o in {rows[i]['order_id'] for i in idx[m]}]):.1f}%")

say()
say("LOGISTIC WEIGHTS (EARLY model; + pushes toward return; features standardised) - top 25 by size")
coef = sorted(zip(lr.coef_[0], FEAT), key=lambda z: -abs(z[0]))[:25]
for c, f in coef:
    say(f"  {c:+.3f}  {f}")

open(os.path.join(OUT, f"{TAG}_report.txt"), "w").write("\n".join(lines))
json.dump({"features": FEAT, "median": med.tolist(), "mu": mu.tolist(), "sd": sd.tolist(),
           "coef": lr.coef_[0].tolist(), "intercept": float(lr.intercept_[0]), "cat_vals": cat_vals,
           "groups": GROUPS, "split": SPLIT}, open(os.path.join(OUT, f"{TAG}_model.json"), "w"))
