"""
Build the LMD partner funnel data (October 2026 dispatches) from output/partner_funnel/*.json.

Order = unit (CLAUDE.md). Each order belongs to one partner (only 1 of 35k orders was split).
FC and DVS are kept apart everywhere.

Sources joined per order:
  status history  -> partner app actions (platform APP): hold, cancellation_requested,
                     return_requested, delivered; pickup = first 'verified'.
  call log        -> every dial on the order's packages (ends 1 Nov 01:15 IST).
  audits          -> what was said on connected calls. Call time = linked call-log row, else
                     S3 recording upload - 3.3 min (recording_times.json). Calls to Saathi
                     numbers are set aside (user, 2026-11-17).

Each partner hold / cancel request / return request is checked against the calls in the
12 h before it (to 15 min after, for clock noise). All times are IST wall-clock as stored.

Writes output/partner_funnel/partner_funnel_data.json (aggregates only -- no phone numbers;
farmer-free summaries are kept only for a few example events per partner).
Usage: python3 scripts/build_partner_funnel.py
"""
import collections as C
import json
import os
import statistics as st
from datetime import datetime as D, timedelta as T

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(BASE, "output", "partner_funnel")
LOG_END = D(2026, 11, 1, 1, 15)          # last call-log row
BEFORE, AFTER = T(hours=12), T(minutes=15)
MIN_ORDERS = 30                           # partner must have this many orders to be grouped
NEG = ("hold", "cancellation_requested", "return_requested")
DONE = {"delivered"}
BACK = {"returned", "return_in_transit", "process_for_return", "return_manifest_created", "archive",
        "returned_by_lmd", "returned_in_returnfc", "return_requested", "cancellation_requested"}
LOST = {"missing", "missing_in_transit", "missing_in_returns", "misplaced_by_lp", "misplaced_in_returns_by_lp"}
DECISIVE = {"farmer_cancel", "partner_cancel_on_call", "farmer_later", "partner_hold_on_call", "farmer_wants_delivery"}
REAL = {"DELIVERY_CONFIRMED", "DELIVERY_ON_HOLD", "DELIVERY_CANCELLED"}
# Reasons about the partner / stock / routing, not the farmer -- no farmer call is needed for these.
PARTNER_SIDE = {"inventory not available at store", "delivery partner issue", "saathi store is closed",
                "partner not available", "partner denied due to pricing/margin", "bill not available",
                "parcel of another area"}
NOT_CONTACTABLE = {"Customer not contactable", "Customer Not Available / Contactable"}


def P(s):
    return D.fromisoformat(str(s)[:19]) if s else None


def load(n):
    with open(os.path.join(DIR, n), encoding="utf-8") as f:
        return json.load(f)


def med(xs):
    return round(st.median(xs), 1) if xs else None


def pct(n, d):
    return round(100 * n / d, 1) if d else None


def audit_says(a, t):
    """What the audited call says, relative to a partner action at time t."""
    o, act, by = a["call_outcome"], a["action_type"], a["action_initiated_by"]
    dates = [d for d in (a["delivery_date"], a["alternate_delivery_date"]) if d and str(d)[:4] == "2026"]
    later = any(str(d)[:10] > t.date().isoformat() for d in dates)
    if o == "DELIVERY_CANCELLED":
        return "farmer_cancel" if by == "FARMER" else "partner_cancel_on_call"
    if o == "DELIVERY_ON_HOLD":
        return "farmer_later" if by == "FARMER" else "partner_hold_on_call"
    if o == "DELIVERY_CONFIRMED":
        return "farmer_later" if later else "farmer_wants_delivery"
    return "talked_no_decision"     # FOLLOW_UP_REQUIRED / NOT_ENOUGH_DATA


GROUPS = ["Mismatch risk", "Low effort", "Below peers", "On track", "Strong", "Too few orders"]


def group_of(r):
    """One primary group per partner (first rule that fits). Same rules for FC and DVS."""
    why = []
    if r["orders"] < MIN_ORDERS:
        return "Too few orders", [f"only {r['orders']} orders (need {MIN_ORDERS})"]
    mp100 = 100 * r["missed_promise"] / r["orders"]
    if r["mismatch"] >= 8 and (r["mismatch_pct"] or 0) >= 15:
        why.append(f"{r['mismatch']} of {r['cr_n'] + r['holds']} actions ({r['mismatch_pct']}%) go against the call or had no dial")
        return "Mismatch risk", why
    if r["cr_noreach"] >= 5 and r["cr_vis"] and 100 * r["cr_noreach"] / r["cr_vis"] >= 40:
        why.append(f"{r['cr_noreach']} of {r['cr_vis']} cancel/return requests raised without reaching the farmer")
    if mp100 >= 15:
        why.append(f"{r['missed_promise']} holds after the farmer said 'deliver now' ({mp100:.0f} per 100 orders)")
    if why:
        return "Low effort", why
    if r["vs_peer"] <= -10:
        return "Below peers", [f"delivered {r['delivered_pct']}% vs {r['peer_delivered_pct']}% expected for its states"]
    if r["vs_peer"] >= 5:
        return "Strong", [f"delivered {r['delivered_pct']}% vs {r['peer_delivered_pct']}% expected, no flags"]
    return "On track", ["no flags; delivery close to peers"]


def main():
    pk = load("packages.json")
    hist = load("history.json")
    logs = load("call_log.json")
    auds = load("audits.json")
    rect = load("recording_times.json")
    fr = {f["franchise_id"]: f for f in load("franchises.json")}
    meta = load("extract_meta.json")

    # ---- orders -------------------------------------------------------------------------------
    pkg_order = {p["package_id"]: p["order_id"] for p in pk}
    orders = {}
    for p in pk:
        o = orders.setdefault(p["order_id"], {
            "order_id": p["order_id"], "type": p["pkg_type"], "partner": p["to_franchise_id"],
            "state": (p["state"] or "Unknown").strip().title(), "pkgs": [], "statuses": [],
            "dispatched": P(p["dispatched_at"])})
        o["pkgs"].append(p["package_id"])
        o["statuses"].append(p["current_status"])
        o["dispatched"] = min(o["dispatched"], P(p["dispatched_at"]))

    ev = C.defaultdict(list)
    for h in hist:
        ev[pkg_order[h["package_id"]]].append(h)
    lg = C.defaultdict(list)
    saathi_log_ids = {a["log_obj_id"] for a in auds if a["to_saathi"] and a["log_obj_id"]}
    for l in logs:
        if l["obj_id"] in saathi_log_ids or not l["startTime"]:
            continue
        l["end"] = P(l["endTime"] or l["startTime"])
        l["talk"] = (l["conversationDuration"] or 0) > 0
        lg[pkg_order[l["package_id"]]].append(l)
    au = C.defaultdict(list)
    saathi_orders = set()
    for a in auds:
        oid = pkg_order[a["package_id"]]
        if a["to_saathi"]:
            saathi_orders.add(oid)
            continue
        a["end"] = P(a["call_end"]) or P(rect.get(a["call_id"]))
        if a["end"]:
            au[oid].append(a)

    # ---- per order facts ------------------------------------------------------------------------
    events = []          # partner negative actions, classified
    for oid, o in orders.items():
        E = sorted(ev[oid], key=lambda h: h["created_on"])
        Lo = sorted(lg[oid], key=lambda l: l["end"])
        Ao = sorted(au[oid], key=lambda a: a["end"])
        st_ = set(o["statuses"])
        if st_ <= DONE:
            o["outcome"] = "Delivered"
        elif st_ & DONE:
            o["outcome"] = "Partly delivered"
        elif st_ & LOST:
            o["outcome"] = "Lost / missing"
        elif st_ <= BACK:
            o["outcome"] = "Returned / cancelled"
        else:
            o["outcome"] = "Still open"
        pick = [P(h["created_on"]) for h in E if h["delivery_status"] == "verified"]
        dlv = [P(h["created_on"]) for h in E if h["delivery_status"] == "delivered"]
        o["picked"] = min(pick) if pick else None
        o["delivered_at"] = min(dlv) if dlv else None
        o["dials"] = len(Lo)
        o["dials_talk"] = sum(l["talk"] for l in Lo)
        o["audits"] = len(Ao)
        o["dialled"] = bool(Lo or Ao)
        o["talked"] = bool(Ao or any(l["talk"] for l in Lo))
        o["real_talk"] = any(a["call_outcome"] in REAL for a in Ao)
        first_call = min([l["end"] for l in Lo] + [a["end"] for a in Ao], default=None)
        o["first_call"] = first_call
        o["saathi_contact"] = oid in saathi_orders
        o["audit_rows"] = Ao
        o["holds"] = 0
        o["neg_events"] = []
        seen_hold_days = set()
        for h in E:
            s = h["delivery_status"]
            if s not in NEG or h["platform"] != "APP":
                continue
            t = P(h["created_on"])
            if s == "hold":
                key = (h["package_id"], t.date())
                if key in seen_hold_days:
                    continue           # partner re-holding the same package the same day
                seen_hold_days.add(key)
                o["holds"] += 1
            wa = [a for a in Ao if t - BEFORE <= a["end"] <= t + AFTER]
            wl = [l for l in Lo if t - BEFORE <= l["end"] <= t + AFTER]
            visible = t <= LOG_END
            kind = "hold" if s == "hold" else "cancel_return"
            if wa:
                said = audit_says(wa[-1], t)
            elif any(l["talk"] for l in wl):
                said = "talked_not_audited"
            elif wl:
                said = "dialled_not_reached"
            else:
                said = "no_dial" if visible else "no_conversation_after_log_end"
            reason = h["reason"] or "(no reason)"
            # Only a call where the farmer actually gave an answer counts as "they talked" --
            # dropped calls, silence and wrong numbers come out as FOLLOW_UP / NOT_ENOUGH_DATA.
            if kind == "hold" and reason in NOT_CONTACTABLE and said in DECISIVE:
                flag = "says_not_contactable_but_talked"
            else:
                flag = None
            prior_dials = sum(1 for l in Lo if l["end"] <= t + AFTER)
            prior_talk = any(a["end"] <= t + AFTER for a in Ao) or any(l["talk"] and l["end"] <= t + AFTER for l in Lo)
            e = {"order_id": oid, "type": o["type"], "partner": o["partner"], "state": o["state"],
                 "kind": kind, "status": s, "at": t, "reason": reason, "said": said, "flag": flag,
                 "visible": visible, "prior_dials": prior_dials, "prior_talk": prior_talk,
                 "summary": (wa[-1]["summary"] if wa else None), "outcome": None}
            o["neg_events"].append(e)
            events.append(e)
        for e in o["neg_events"]:
            e["outcome"] = o["outcome"]

    # ---- event verdicts ---------------------------------------------------------------------------
    def verdict(e):
        s = e["said"]
        if e["reason"].strip().lower() in PARTNER_SIDE:
            return "Partner-side reason (no farmer call needed)"
        if e["kind"] == "cancel_return":
            return {
                "farmer_cancel": "Backed: farmer asked to cancel/return",
                "partner_cancel_on_call": "Partner decided on the call",
                "farmer_wants_delivery": "Against call: farmer wanted delivery",
                "farmer_later": "Against call: farmer did not say cancel",
                "partner_hold_on_call": "Partner decided on the call",
                "talked_no_decision": "Talked, no clear answer",
                "talked_not_audited": "Talked, no clear answer",
                "dialled_not_reached": "No conversation: dialled, not reached",
                "no_dial": "No conversation: no dial at all",
            }.get(s, "No conversation seen (after 1 Nov)")
        if e["flag"]:
            return "Against call: 'not contactable' but they talked"
        return {
            "farmer_later": "Backed: farmer asked to wait",
            "farmer_cancel": "Backed: farmer asked to wait",
            "partner_hold_on_call": "Partner decided on the call",
            "partner_cancel_on_call": "Partner decided on the call",
            "farmer_wants_delivery": "Farmer was ready, partner held",
            "talked_no_decision": "Talked, no clear answer",
            "talked_not_audited": "Talked, no clear answer",
            "dialled_not_reached": "Backed: dialled, not reached",
            "no_dial": "No conversation: no dial at all",
        }.get(s, "No conversation seen (after 1 Nov)")

    for e in events:
        e["verdict"] = verdict(e)
        e["bad"] = e["verdict"].startswith("Against call") or e["verdict"] == "No conversation: no dial at all"
        e["missed_promise"] = e["verdict"] == "Farmer was ready, partner held"
        e["no_talk"] = e["verdict"].startswith("No conversation")

    # ---- funnels ----------------------------------------------------------------------------------
    def funnel(os_):
        n = len(os_)
        steps = [
            ("Dispatched to partner", n),
            ("Partner called the farmer", sum(1 for o in os_ if o["dialled"])),
            ("Call connected", sum(1 for o in os_ if o["talked"])),
            ("Farmer gave a clear answer", sum(1 for o in os_ if o["real_talk"])),
        ]
        out = C.Counter(o["outcome"] for o in os_)
        return {"n": n, "steps": steps, "outcomes": dict(out),
                "picked": sum(1 for o in os_ if o["picked"])}

    def week(o):
        d = o["dispatched"].day
        return "1-7 Oct" if d <= 7 else "8-14 Oct" if d <= 14 else "15-21 Oct" if d <= 21 else "22-31 Oct"

    data = {"meta": {"extracted_at_utc": meta["extracted_at_utc"], "log_end": LOG_END.isoformat(),
                     "min_orders": MIN_ORDERS, "saathi_contact_orders": len(saathi_orders),
                     "saathi_calls_set_aside": sum(1 for a in auds if a["to_saathi"])},
            "types": {}}

    for typ in ("FC", "DVS"):
        os_ = [o for o in orders.values() if o["type"] == typ]
        ev_t = [e for e in events if e["type"] == typ]
        T_ = {"funnel": funnel(os_), "weeks": {}, "states": {}}
        for w in ("1-7 Oct", "8-14 Oct", "15-21 Oct", "22-31 Oct"):
            T_["weeks"][w] = funnel([o for o in os_ if week(o) == w])
        # how the outcome relates to calling
        T_["outcome_by_contact"] = {}
        for lab, f in (("Talked to farmer", lambda o: o["talked"]),
                       ("Called, never talked", lambda o: o["dialled"] and not o["talked"]),
                       ("No call seen", lambda o: not o["dialled"])):
            sub = [o for o in os_ if f(o)]
            T_["outcome_by_contact"][lab] = {"n": len(sub), "outcomes": dict(C.Counter(o["outcome"] for o in sub))}
        # partner actions
        T_["actions"] = {}
        for kind in ("cancel_return", "hold"):
            sub = [e for e in ev_t if e["kind"] == kind]
            T_["actions"][kind] = {
                "n": len(sub), "orders": len({e["order_id"] for e in sub}),
                "verdicts": dict(C.Counter(e["verdict"] for e in sub)),
                "reasons": {r: {"n": n, "verdicts": dict(C.Counter(e["verdict"] for e in sub if e["reason"] == r))}
                            for r, n in C.Counter(e["reason"] for e in sub).most_common(12)},
            }
        # audit checklist (conversations on this type)
        A_ = [a for o in os_ for a in o["audit_rows"]]
        T_["audit_n"] = len(A_)
        T_["audit_pass"] = {k: pct(sum(1 for a in A_ if str(a[k]).upper() == "YES"), len(A_))
                            for k in ("a1", "a2", "a3", "a4", "a5", "a6", "a7", "a8", "a9", "a10")}
        T_["audit_outcomes"] = dict(C.Counter(a["call_outcome"] for a in A_))
        # per state delivered % (peer baseline)
        by_state = C.defaultdict(list)
        for o in os_:
            by_state[o["state"]].append(o)
        peer = {s: sum(o["outcome"] == "Delivered" for o in v) / len(v) for s, v in by_state.items()}
        T_["states"] = {s: {"orders": len(v), "delivered_pct": pct(sum(o["outcome"] == "Delivered" for o in v), len(v)),
                            "returned_pct": pct(sum(o["outcome"] == "Returned / cancelled" for o in v), len(v))}
                        for s, v in sorted(by_state.items(), key=lambda kv: -len(kv[1]))}

        # ---- partners ----
        parts = C.defaultdict(list)
        for o in os_:
            parts[o["partner"]].append(o)
        rows = []
        for pid, po in parts.items():
            n = len(po)
            pe = [e for e in ev_t if e["partner"] == pid]
            cr = [e for e in pe if e["kind"] == "cancel_return"]
            hd = [e for e in pe if e["kind"] == "hold"]
            states = C.Counter(o["state"] for o in po)
            exp = sum(peer[o["state"]] for o in po) / n
            dlv = sum(o["outcome"] == "Delivered" for o in po)
            ret = sum(o["outcome"] == "Returned / cancelled" for o in po)
            pick_h = [(o["picked"] - o["dispatched"]).total_seconds() / 3600 for o in po if o["picked"]]
            dlv_h = [(o["delivered_at"] - o["picked"]).total_seconds() / 3600 for o in po
                     if o["delivered_at"] and o["picked"] and o["delivered_at"] >= o["picked"]]
            first_h = [(o["first_call"] - o["picked"]).total_seconds() / 3600 for o in po
                       if o["first_call"] and o["picked"] and o["picked"] <= LOG_END - T(days=2)]
            vis = [o for o in po if o["dispatched"] <= LOG_END - T(days=5)]
            A_p = [a for o in po for a in o["audit_rows"]]
            cr_against = sum(1 for e in cr if e["verdict"].startswith("Against call"))
            cr_noconv = sum(1 for e in cr if e["no_talk"])
            cr_backed = sum(1 for e in cr if e["verdict"].startswith("Backed"))
            hd_nodial = sum(1 for e in hd if e["verdict"] == "No conversation: no dial at all")
            hd_nc = sum(1 for e in hd if e["flag"])
            quick = [e for e in pe if e["visible"] and e["prior_dials"] <= 1 and not e["prior_talk"]]
            cr_vis = [e for e in cr if e["visible"]]
            cr_noreach = sum(1 for e in cr_vis if e["verdict"] in ("No conversation: dialled, not reached",
                                                                    "No conversation: no dial at all"))
            cr_nodial = sum(1 for e in cr if e["verdict"] == "No conversation: no dial at all")
            mismatch = cr_against + cr_nodial + hd_nc + hd_nodial
            acts = len(cr) + len(hd)
            vis_neg = [e for e in pe if e["visible"]]
            f = fr.get(pid, {})
            rows.append({
                "id": pid, "name": (f.get("name") or "").strip().title() or f"Partner {pid}",
                "login": f.get("username"), "active": f.get("is_active"),
                "state": states.most_common(1)[0][0], "orders": n,
                "delivered_pct": pct(dlv, n), "returned_pct": pct(ret, n),
                "open_pct": pct(sum(o["outcome"] == "Still open" for o in po), n),
                "peer_delivered_pct": round(100 * exp, 1), "vs_peer": round(100 * (dlv / n - exp), 1),
                "picked_pct": pct(sum(1 for o in po if o["picked"]), n),
                "pickup_h": med(pick_h), "deliver_h": med(dlv_h), "first_call_h": med(first_h),
                "called_pct": pct(sum(o["dialled"] for o in po), n),
                "talked_pct": pct(sum(o["talked"] for o in po), n),
                "dials_per_order": round(sum(o["dials"] for o in vis) / len(vis), 2) if vis else None,
                "reach_pct": pct(sum(o["dials_talk"] for o in vis), sum(o["dials"] for o in vis)),
                "cr_n": len(cr), "cr_backed": cr_backed, "cr_against": cr_against, "cr_noconv": cr_noconv,
                "cr_bad_pct": pct(cr_against + sum(1 for e in cr if e["verdict"] == "No conversation: no dial at all"), len(cr)),
                "cr_unbacked_pct": pct(len(cr) - cr_backed, len(cr)),
                "holds": len(hd), "holds_per_order": round(len(hd) / n, 2),
                "hold_nodial": hd_nodial, "hold_not_contactable_talked": hd_nc,
                "missed_promise": sum(1 for e in hd if e["missed_promise"]),
                "cr_vis": len(cr_vis), "cr_noreach": cr_noreach, "cr_nodial": cr_nodial,
                "mismatch": mismatch, "mismatch_pct": pct(mismatch, acts),
                "no_call_orders_pct": pct(sum(1 for o in po if not o["dialled"]), n),
                "quick_n": len(quick), "quick_pct": pct(len(quick), len(vis_neg)),
                "audits": len(A_p),
                "a5": pct(sum(str(a["a5"]).upper() == "YES" for a in A_p), len(A_p)),
                "a6": pct(sum(str(a["a6"]).upper() == "YES" for a in A_p), len(A_p)),
                "a7": pct(sum(str(a["a7"]).upper() == "YES" for a in A_p), len(A_p)),
                "a9": pct(sum(str(a["a9"]).upper() == "YES" for a in A_p), len(A_p)),
                "conflicts": sum(str(a["conflict"]).upper() == "YES" for a in A_p),
                "examples": [{"at": e["at"].strftime("%d %b %H:%M"), "status": e["status"], "reason": e["reason"],
                              "verdict": e["verdict"], "summary": e["summary"], "order": e["order_id"]}
                             for e in sorted(pe, key=lambda e: (not e["bad"], e["at"])) if (e["bad"] or e["missed_promise"]) and e["summary"]][:8],
            })
        for r in rows:
            r["group"], r["why"] = group_of(r)
        T_["partners"] = rows
        data["types"][typ] = T_

    json.dump(data, open(os.path.join(DIR, "partner_funnel_data.json"), "w", encoding="utf-8"),
              ensure_ascii=False, default=str)
    # quick print
    for typ, T_ in data["types"].items():
        print(f"\n== {typ}: {T_['funnel']['n']:,} orders")
        for s, v in T_["funnel"]["steps"]:
            print(f"  {s:32s} {v:7,}")
        print("  outcomes", T_["funnel"]["outcomes"])
        for k, v in T_["actions"].items():
            print(f"  {k}: {v['n']:,} on {v['orders']:,} orders")
            for vd, c in sorted(v["verdicts"].items(), key=lambda x: -x[1]):
                print(f"     {c:6,}  {vd}")
        print("  outcome by contact", {k: (v["n"], v["outcomes"].get("Delivered", 0)) for k, v in T_["outcome_by_contact"].items()})
        print("  groups", C.Counter(r["group"] for r in T_["partners"]))
        big = [r for r in T_["partners"] if r["orders"] >= MIN_ORDERS]
        print(f"  partners {len(T_['partners'])}, with >= {MIN_ORDERS} orders: {len(big)} covering {sum(r['orders'] for r in big):,} orders")


if __name__ == "__main__":
    main()
