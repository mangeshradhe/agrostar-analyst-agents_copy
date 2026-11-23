"""
Build the "How to save an order" dashboard (LMD, October 2026).

One agenda: an order should close as cancelled/returned only when the farmer says so.
Two groups of returned/cancelled orders, every call on each order read by hand, grouped by the fix
that would have saved them:
  saved_orders/  - 260 orders where the farmer's last call before the partner's request said "deliver"
  later_orders/  - 623 orders where that last call had the farmer asking for a later date
  dvs_archived/  - 45 more DVS orders archived with a delivery_cancellationrequest where the LMD call said
                   "deliver" or "later" (build_dvs_archived_timelines.py; the other 242 of those 287 are above)
(the 11 orders in both of the first two are kept only in saved_orders).

Input (per group folder under output/):
  timelines.json  (build_saved_order_timelines.py)
  verdicts.txt    (hand verdict per order after reading every call)
  levers.txt      (save lever per order, from the verdict notes)
  triage.json     (later_orders only: order index -> order id)
  + output/partner_funnel/audits.json, packages.json, partner_funnel_data.json
Output:
  dashboard/save_an_order.html  (from dashboard/save_order_template.html)

The page embeds direct <audio> links to the call recordings and farmer call summaries:
keep it local, do NOT publish it as a Claude Artifact (CSP blocks the audio) and do not commit it.
Times are IST wall-clock (stored with a misleading +00:00 label).
Usage: python3 scripts/build_save_order_dashboard.py
"""
import collections as C
import json
import os
import re
from datetime import datetime as D

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "output")
PFD = os.path.join(OUT, "partner_funnel")
COHORTS = [("saved_orders", "Last call said “deliver”"), ("later_orders", "Farmer asked for a later date"),
           ("dvs_archived", "DVS cancel request")]


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def P(s):
    return D.fromisoformat(str(s)[:19]) if s else None


def read_codes(path):
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line[:1].isdigit():
                parts = line.rstrip("\n").split("|", 2)
                out[int(parts[0])] = parts[1:]
    return out


def sub_reason(code, note):
    if code == "BD":
        return "Partner delayed, then farmer gave up"
    n = note.lower()
    if any(k in n for k in ("money", "payment", "phonepe", "part pay", "no funds", "salary", "cash", "credit")):
        return "Farmer short of money"
    return "Farmer kept postponing or was away"


PF = load(os.path.join(PFD, "partner_funnel_data.json"))
fr = {(t, str(p["id"])): p for t in PF["types"] for p in PF["types"][t]["partners"]}
returned = {t: PF["types"][t]["funnel"]["outcomes"].get("Returned / cancelled", 0) for t in PF["types"]}

cohort_orders = []          # (cohort label, timeline order, verdict, lever)
seen = set()
for folder, label in COHORTS:
    d = os.path.join(OUT, folder)
    T = load(os.path.join(d, "timelines.json"))
    V = read_codes(os.path.join(d, "verdicts.txt"))
    L = read_codes(os.path.join(d, "levers.txt"))
    if os.path.exists(os.path.join(d, "triage.json")):      # indices refer to triage order (overlap dropped)
        by_id = {o["order_id"]: o for o in T}
        T = [by_id[r["order"]] for r in load(os.path.join(d, "triage.json"))]
    assert len(V) == len(T) == len(L), (folder, len(V), len(T), len(L))
    for i, o in enumerate(T):
        assert o["order_id"] not in seen, o["order_id"]
        seen.add(o["order_id"])
        cohort_orders.append((label, o, V[i], L[i][0]))

pkgs = [p for p in load(os.path.join(PFD, "packages.json")) if p["order_id"] in seen]
pkg_order = {p["package_id"]: p["order_id"] for p in pkgs}
geo = {p["order_id"]: p for p in pkgs}
rect = load(os.path.join(PFD, "recording_times.json"))   # call end time when call_end is missing (same as timelines)
calls = C.defaultdict(list)
for a in load(os.path.join(PFD, "audits.json")):
    if a["package_id"] in pkg_order and not a["to_saathi"]:   # same filter as the timelines
        calls[pkg_order[a["package_id"]]].append(a)

rows = []
for label, o, (code, note), lever in cohort_orders:
    fa = min(P(x) for x in o["flagged_request_at"])
    st = next((x["detail"] for x in o["timeline"] if x["what"] == "STATUS" and P(x["at"]) == fa
               and x["detail"].startswith(("return_requested", "cancellation_requested"))), "")
    if not st:      # DVS cancellation request (dvs_archived): the request row itself carries the reason
        st = "cancellation_requested " + next((x["detail"] for x in o["timeline"] if x["what"] == "CREQ"
                                               and P(x["at"]) == fa and 'reason="' in x["detail"]),
                                          'reason="(request left as draft, no reason)"')
    kind = "Return" if st.startswith("return") else "Cancel"
    reason = st.split('reason="')[1].rstrip('"').strip().capitalize() if 'reason="' in st else "(none)"
    cl = []
    for a in calls[o["order_id"]]:
        end = P(a["call_end"]) or P(rect.get(a["call_id"])) or D(1900, 1, 1)
        cl.append({"at": end.isoformat(), "outcome": a["call_outcome"], "by": a["action_initiated_by"],
                   "dur": a["dur_s"], "summary": a["summary"], "rec": a.get("rec_url") or ""})
    cl.sort(key=lambda c: c["at"])
    n_tl = sum(1 for x in o["timeline"] if x["what"] == "CALL")
    assert len(cl) == n_tl, (o["order_id"], len(cl), n_tl)
    before = [c for c in cl if P(c["at"]) <= fa]
    yes_before = [c for c in before if c["outcome"] == "DELIVERY_CONFIRMED"]
    disp = [P(x["at"]) for x in o["timeline"] if x["detail"].startswith("in_transit")]
    final = next((x["detail"].split(" ")[0].replace("_", " ") for x in reversed(o["timeline"]) if x["what"] == "STATUS"), "")
    f = fr.get((o["type"], str(o["partner"])), {})
    g = geo.get(o["order_id"], {})
    rows.append({
        "order": o["order_id"], "type": o["type"], "cohort": label, "lever": lever, "code": code, "note": note,
        "sub": sub_reason(code, note) if lever == "cant_take_today" else "",
        "partner": f.get("login") or str(o["partner"]), "partner_name": f.get("name") or "",
        "group": f.get("group") or "Too few orders", "state": o.get("state") or "", "district": g.get("district") or "",
        "req_at": fa.isoformat(), "req_kind": kind, "req_reason": reason, "final": final,
        "days_after_dispatch": round((fa - min(disp)).total_seconds() / 86400, 1) if disp else None,
        "gap_yes_min": round((fa - P(yes_before[-1]["at"])).total_seconds() / 60) if yes_before else None,
        "gap_call_min": round((fa - P(before[-1]["at"])).total_seconds() / 60) if before else None,
        "n_yes": sum(1 for c in cl if c["outcome"] == "DELIVERY_CONFIRMED"),
        "n_no": sum(1 for c in cl if c["outcome"] == "DELIVERY_CANCELLED"),
        "calls": cl})

# How DVS cancellation requests close (all October DVS orders archived after in-transit with a request)
arch_all = load(os.path.join(PFD, "archived_cancel_orders.json"))
apk = {x["pkg"]: x for x in arch_all}
reqs = C.defaultdict(list)
for r in load(os.path.join(PFD, "cancellation_requests.json")):
    if r["package_id"] in apk:
        reqs[r["package_id"]].append(r)
arch_at = {}
for h in load(os.path.join(PFD, "history.json")):
    if h["package_id"] in apk and h["delivery_status"] == "archive":
        arch_at.setdefault(h["package_id"], (P(h["created_on"]), h["platform"]))


# Decision = last accepted/rejected row in the request HISTORY up to the archive (+2 min). Do not use the
# request table's request_status: it often still says "requested" after a call-centre agent accepted it.
def decision(p):
    a = arch_at[p][0]
    rows = sorted(reqs[p], key=lambda r: r["h_created"])
    dec = [r for r in rows if r["h_status"] in ("accepted", "rejected") and (P(r["h_created"]) - a).total_seconds() <= 120]
    first = min((P(r["h_created"]) for r in rows if r["h_status"] == "requested"), default=min(P(r["h_created"]) for r in rows))
    return (dec[-1] if dec else None), first


def med(v):
    v = sorted(v)
    return v[len(v) // 2] if v else None


fl = C.Counter()
acc_h, rej_min = [], []
for p, x in apk.items():
    if p not in arch_at:
        continue
    d, first = decision(p)
    a_at, a_by = arch_at[p]
    path = "otp" if x["path"] == "Farmer OTP" else "ticket"
    fl[path] += 1
    if d is None:
        fl[path + "_none"] += 1
        fl[path + "_none_same_min"] += abs((a_at - first).total_seconds()) <= 120
    elif d["h_status"] == "accepted":
        fl["accepted"] += 1
        fl["accepted_same_min"] += abs((a_at - P(d["h_created"])).total_seconds()) <= 120
        fl["accepted_not_reached"] += "Not Available" in (d["reason"] or "")
        acc_h.append((P(d["h_created"]) - first).total_seconds() / 3600)
    else:
        fl["rejected"] += 1
        fl["rejected_deliver"] += (d["reason"] or "").startswith("REJECT AND DELIVER")
        fl["rejected_by_lmd"] += a_by != "System"
        rej_min.append((a_at - P(d["h_created"])).total_seconds() / 60)
# OTP orders closed with no decision row: is there an audited call in the 30 min before the archive where a code is given?
code_re = re.compile(r"\b(otp|code|4-digit|four-digit)\b", re.I)
otp_calls = C.defaultdict(list)
for a in load(os.path.join(PFD, "audits.json")):
    if a["package_id"] in apk and apk[a["package_id"]]["path"] == "Farmer OTP" and not a["to_saathi"]:
        e = P(a["call_end"]) or P(rect.get(a["call_id"]))
        if e:
            otp_calls[a["package_id"]].append((e, a["summary"] or ""))
for p, x in apk.items():
    if x["path"] != "Farmer OTP" or p not in arch_at or decision(p)[0] is not None:
        continue
    near = [sm for t, sm in otp_calls[p] if -1800 <= (t - arch_at[p][0]).total_seconds() <= 600]
    if not near:
        fl["otp_no_call"] += 1
        continue
    hit = " ".join(sm for sm in near if code_re.search(sm)).lower()
    if not hit:
        fl["otp_call_no_code"] += 1
    elif "cancel" in hit:
        fl["otp_code_cancel"] += 1
    elif "deliver" in hit:
        fl["otp_code_delivery"] += 1
    else:
        fl["otp_code_unspecified"] += 1
dvs_flow = dict(fl, total=len(apk), accept_median_h=round(med(acc_h)), rejected_median_h=round(med(rej_min) / 60),
                rejected_within_1h=sum(1 for m in rej_min if m <= 60))

tx_check = {"confirms": sum("[transcript confirms" in r["note"] for r in rows),
            "weaker": sum("[transcript: weaker" in r["note"] for r in rows),
            "contradicts": sum("[transcript contradicts" in r["note"] for r in rows),
            "sample": sum("[sample transcript check" in r["note"] for r in rows),
            "sample_moved": sum("[sample transcript check: moved" in r["note"] for r in rows),
            "sure_weaker": sum("[transcript: weaker" in r["note"] for r in rows if r["lever"] in ("cancel_after_yes", "before_date")),
            "sure_unseen_call": sum("unaudited" in r["note"] for r in rows if r["lever"] in ("cancel_after_yes", "before_date")),
            "sure_family": sum("[said by a family member" in r["note"] for r in rows if r["lever"] in ("cancel_after_yes", "before_date")),
            "not_lost_now": sum("not lost" in r["note"] for r in rows),
            "still_open_now": sum("still cancellation_requested" in r["note"] or "between warehouses" in r["note"] for r in rows)}

data = {"built": D.now().strftime("%d %b %Y"), "returned": returned, "cohorts": [c[1] for c in COHORTS],
        "n_calls": sum(len(r["calls"]) for r in rows), "orders": rows, "dvs_flow": dvs_flow, "tx_check": tx_check}

tpl = open(os.path.join(BASE, "dashboard", "save_order_template.html"), encoding="utf-8").read()
assert "/*__DATA__*/null" in tpl
out = os.path.join(BASE, "dashboard", "save_an_order.html")
with open(out, "w", encoding="utf-8") as f:
    f.write(tpl.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
print(len(rows), "orders,", data["n_calls"], "calls")
for lab in data["cohorts"]:
    print(" ", lab, C.Counter(r["lever"] for r in rows if r["cohort"] == lab))
print("wrote", out, round(os.path.getsize(out) / 1e6, 2), "MB")
