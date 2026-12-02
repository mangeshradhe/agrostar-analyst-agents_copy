"""Build the daily coaching brief + incremental metrics from saved reads (no judging; formatting and counting only).
  /usr/bin/python3 -W ignore scripts/build_brief.py [--date YYYY-MM-DD] [--tag daily]
Writes output/brief_<date>.md, output/coaching_data.json (all days, for a dashboard) and output/daily_metrics.csv.
Optional agent_map.csv in the project root: agent_id,agent_name,team_leader  (without it, agents are shown by id, one team)."""
import argparse, collections, csv, datetime, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import OUT, ROOT, t_minus_2, cohort_path, load_reads

LABEL = {
 "booked_despite_not_now": "Booked after the farmer said not now or already has it",
 "booked_despite_no_cash": "Booked after the farmer said no money now",
 "booked_despite_ask_family": "Booked while the farmer still had to ask family",
 "order_grew_beyond_ask": "Order grew beyond what the farmer asked",
 "village_not_served_not_warned": "Village not served and the farmer was not warned",
 "earlier_order_ignored": "Earlier order problem was not addressed",
 "cancel_later_or_refuse_advice": "Told the farmer he can cancel or refuse later",
 "delivery_promise_unchecked": "Booked without addressing the farmer's doubt about receiving",
 "cod_or_kit_not_explained": "Payment or kit not explained",
 "points_burn_call": "Call to use points without a real need",
 "pushed_past_objection": "Pushed past the farmer's objection",
 "exaggerated_claim": "Made a specific promise that cannot be known",
 "verification_call_scripted": "Scripted the farmer's answers for a verification call",
 "order_in_name_for_other_buyer": "Booked in the farmer's name for another buyer",
 "delivery_date_not_stated": "Did not tell the farmer when it will arrive",
 "delivery_later_than_need": "Delivery is later than the farmer needs it",
 "delivery_earlier_than_farmer_wants": "Delivery is earlier than the farmer can take it"}
PLABEL = {
 "need_established_first": "Asked about the crop and need first", "honest_timeline": "Gave an honest delivery time or limit",
 "delivery_logistics_confirmed": "Confirmed address and delivery details", "payment_explained": "Explained payment clearly",
 "objection_answered": "Answered the farmer's worry", "farmer_led_quantity": "Kept the order to what the farmer asked",
 "clean_hold_offered": "Offered a callback instead of forcing a booking", "strong_intent_verified": "Farmer volunteered need and date",
 "replacement_window_explained": "Explained the replacement window", "credit_or_coupon_explained": "Explained credit or coupon"}
PRIORITY = ["objection_answered", "honest_timeline", "need_established_first", "delivery_logistics_confirmed", "payment_explained",
            "replacement_window_explained", "credit_or_coupon_explained", "farmer_led_quantity", "clean_hold_offered", "strong_intent_verified"]
SEV = {"HIGH": 0, "NORMAL": 1, "LOW": 2}
MIN_CALLS = 10; REPEAT_DAYS = 3

ap = argparse.ArgumentParser(); ap.add_argument("--date"); ap.add_argument("--tag", default="daily")
a = ap.parse_args(); day = a.date or t_minus_2(); D = datetime.date.fromisoformat(day)
reads = load_reads(os.path.join(OUT, f"reads_{a.tag}.jsonl"))
reads = [r for r in reads if r.get("day")]
amap = {}
mp = os.path.join(ROOT, "agent_map.csv")
if os.path.exists(mp):
    for row in csv.DictReader(open(mp, encoding="utf-8")): amap[row["agent_id"]] = (row.get("agent_name") or row["agent_id"], row.get("team_leader") or "Unassigned")
def plural(n, w): return f"{n} {w}" + ("" if n == 1 else "s")
def nice(aid):
    return " ".join(x.capitalize() for x in str(aid).replace("_", ".").split(".") if x) if aid else "Agent unknown"
def who(aid): return amap.get(aid, (nice(aid), "Unassigned"))

def d(r): return datetime.date.fromisoformat(r["day"])

byday = collections.defaultdict(list)
for r in reads: byday[r["day"]].append(r)
def metrics(rs):
    from common import tier
    T = lambda r, k: any(tier(f["code"], f["severity"]) == k for f in r["read"]["flags"])
    n = len(rs); fl = sum(len(r["read"]["flags"]) for r in rs); fc = sum(1 for r in rs if T(r, 1))   # headline = Tier 1 conduct only
    t2 = sum(1 for r in rs if T(r, 2)); t3 = sum(1 for r in rs if T(r, 3))
    nd = sum(1 for r in rs if any(f["code"] == "delivery_date_not_stated" for f in r["read"]["flags"]))
    wp = sum(1 for r in rs if r["read"]["final_intent"]["value"] in ("WEAK", "WEAK_PUSHED"))
    pc = lambda x: round(100 * x / n, 1) if n else None
    return {"calls": n, "flags": fl, "flagged_calls": fc, "flags_per_100": pc(fl), "flagged_pct": pc(fc), "tier2_pct": pc(t2), "tier3_pct": pc(t3), "no_delivery_time_pct": pc(nd), "weak_intent_pct": pc(wp)}
days = sorted(byday)
daily = {k: metrics(byday[k]) for k in days}
today = byday.get(day, [])
if not today: print(f"No reads saved for {day} (tag {a.tag})."); sys.exit(1)

runs = [json.loads(l) for l in open(os.path.join(OUT, "daily_runs.jsonl"))] if os.path.exists(os.path.join(OUT, "daily_runs.jsonl")) else []
run = next((r for r in reversed(runs) if r["from"] == day and r["to"] == day), None)
orders = run["orders"] if run else None
# 7-day window per agent
win = [r for r in reads if 0 <= (D - d(r)).days <= 6]
prev = [r for r in reads if 7 <= (D - d(r)).days <= 13]
agents = collections.defaultdict(list)
for r in win: agents[r.get("agent_id")].append(r)
tagents = collections.defaultdict(list)
for r in today: tagents[r.get("agent_id")].append(r)

L = []
m = daily[day]; wm = metrics(win); pm = metrics(prev) if prev else None
L.append(f"# Coaching brief: orders dispatched {day} (T-2)\n")
import os as _os
_cp = cohort_path(day); readable = None
if _os.path.exists(_cp):
    _rows = json.load(open(_cp, encoding="utf-8")); readable = sum(1 for r in _rows if r["match"] == "matched" and r["transcript"])
cov = f" of {readable} readable ({orders} orders dispatched; the others had no matched call or only a probable one)" if readable is not None and orders else ""
L.append(f"**{plural(m['calls'], 'call')} read{cov}.** {plural(m['flagged_calls'], 'call')} ({m['flagged_pct']}%) need coaching (Tier 1 conduct); selling pressure (Tier 2) on {m['tier2_pct']}% and delivery gaps (Tier 3) on {m['tier3_pct']}% of calls. "
         f"{plural(m['flags'], 'flag')} of every kind ({m['flags_per_100']} per 100 calls). {m['no_delivery_time_pct']}% of calls never told the farmer when the order arrives.\n")
if pm: L.append(f"Last 7 days: {wm['flags_per_100']} flags per 100 calls (previous 7 days: {pm['flags_per_100']}). "
                f"{'Going down: good.' if wm['flags_per_100'] < pm['flags_per_100'] else 'Not yet going down.'}\n")
else: L.append(f"Last 7 days so far: {wm['flags_per_100']} flags per 100 calls ({wm['calls']} calls). Trend needs a second week.\n")
L.append("## Team trend (flags per 100 calls)\n\n| Day | Calls | Flagged calls | Flags per 100 | No delivery time % | Weak intent % |\n|---|---|---|---|---|---|")
for k in days[-7:]:
    x = daily[k]; L.append(f"| {k} | {x['calls']} | {x['flagged_calls']} | {x['flags_per_100']} | {x['no_delivery_time_pct']} | {x['weak_intent_pct']} |")
L.append("")
# group agents by leader
leaders = collections.defaultdict(list)
for aid in tagents: leaders[who(aid)[1]].append(aid)
def pos_pick(rs):
    seen, out = set(), []
    for code in PRIORITY:
        for r in rs:
            for p in r["read"]["positives"]:
                if p["code"] == code and code not in seen and not r["read"]["flags"]:
                    seen.add(code); out.append((p, r)); break
            if code in seen: break
        if len(out) >= 2: break
    return out
for lead in sorted(leaders):
    L.append(f"## Team leader: {lead}\n")
    for aid in sorted(leaders[lead], key=lambda x: -sum(len(r["read"]["flags"]) for r in tagents[x])):
        rs = tagents[aid]; name = who(aid)[0]; fl = sorted([(f, r) for r in rs for f in r["read"]["flags"]], key=lambda t: SEV[t[0]["severity"]])
        L.append(f"### {name}: {plural(len(rs), 'call')} read, {plural(len(fl), 'flag')}\n")
        if fl:
            L.append("**Coach today**")
            for f, r in fl:
                L.append(f"- **{LABEL.get(f['code'], f['code'])}** ({f['severity'].lower()}, {f['risk']} risk), call {r['call_id']}. {f['what_agent_did']}  \n"
                         f"  Trigger: \"{f['trigger_quote']}\" | End: \"{f['end_state_quote']}\"")
            L.append("")
        pp = pos_pick(rs)
        if pp:
            L.append("**Recognise today**")
            for p, r in pp: L.append(f"- {PLABEL.get(p['code'], p['code'])}, call {r['call_id']}: {p['what_agent_did']}  \n  \"{p['quote']}\"")
            L.append("")
        w = agents[aid]; n = len(w)
        if n >= MIN_CALLS:
            dd = collections.defaultdict(set)
            for r in w:
                for f in r["read"]["flags"]: dd[f["code"]].add(r["day"])
            reg = [(c, len(v)) for c, v in dd.items() if len(v) >= REPEAT_DAYS]
            if reg:
                L.append("**Regular pattern (last 7 days)**: " + "; ".join(f"{LABEL.get(c, c)} on {k} days" for c, k in sorted(reg, key=lambda t: -t[1])) + f" ({n} calls).\n")
            elif not any(r["read"]["flags"] for r in w):
                L.append(f"**Consistently clean this week**: no flags in {n} calls. Recognise this.\n")
        elif fl:
            L.append(f"_Only {plural(n, 'call')} this week, too few to call a pattern._\n")
# data-quality / needs-audio list
low = [r for r in today if r["read"]["reliability"]["confidence"] == "LOW"]
if low:
    L.append("## Check the audio (low confidence reads)\n")
    for r in low: L.append(f"- call {r['call_id']}: {r['read']['reliability']['transcript_quality'].lower().replace('_',' ')}; flags: " + (", ".join(f['code'] for f in r['read']['flags']) or "none"))
    L.append("")
if run: L.append(f"_Not read: {run['probable']} orders with only a probable call match, {run['no_call']} with no call found._")
open(os.path.join(OUT, f"brief_{day}.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
json.dump({"prompt_versions": sorted({r.get("prompt_version") for r in reads if r.get("prompt_version")}), "daily": daily,
           "agents_window_end": day, "agents": {str(k): {"name": who(k)[0], "leader": who(k)[1], "calls_7d": len(v), "flags_7d": sum(len(r["read"]["flags"]) for r in v)} for k, v in agents.items()}},
          open(os.path.join(OUT, "coaching_data.json"), "w"), indent=1)
with open(os.path.join(OUT, "daily_metrics.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["day", "calls", "flagged_calls", "flags", "flags_per_100", "no_delivery_time_pct", "weak_intent_pct"])
    for k in days: x = daily[k]; w.writerow([k, x["calls"], x["flagged_calls"], x["flags"], x["flags_per_100"], x["no_delivery_time_pct"], x["weak_intent_pct"]])
print(f"brief -> output/brief_{day}.md  ({m['calls']} calls, {m['flags']} flags)")
