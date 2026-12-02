"""Validate and save one coaching read (prompt v1). Checks only -- never judges.
  save_read.py <call_id> <read.json> [--tag calib]     validate + append/replace in output/reads_<tag>.jsonl
  save_read.py --validate-all [--tag calib]            re-validate every saved read
Rules: every quote is an exact substring of ONE transcript turn; consistency rules from prompts/coach_prompt_v1.md."""
import json, sys, glob, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import OUT, transcript_hash, prompt_version, load_cohort_rows
tag = sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else "daily"
ARC_FLAGS = {"booked_despite_not_now", "booked_despite_no_cash", "booked_despite_ask_family", "pushed_past_objection"}
BEHAVIOUR = {"order_grew_beyond_ask", "village_not_served_not_warned", "earlier_order_ignored", "cancel_later_or_refuse_advice",
             "delivery_promise_unchecked", "cod_or_kit_not_explained", "points_burn_call", "exaggerated_claim",
             "verification_call_scripted", "order_in_name_for_other_buyer",
             "delivery_date_not_stated", "delivery_later_than_need", "delivery_earlier_than_farmer_wants"}
INTENTS = {"STRONG", "MODERATE", "WEAK", "WEAK_PUSHED", "UNCLEAR"}
def transcripts():
    rows = [r for f in glob.glob(OUT + "/cohort_*.json") for r in json.load(open(f, encoding="utf-8"))]
    return {r["call_id"]: [t[1] for t in r["transcript"]] for r in rows if r["call_id"]}
def check(read, turns):
    errs = []
    def chk(q, where):
        if q is not None and not any(q in t for t in turns): errs.append(f"{where}: quote not found in a single turn: {q[:60]!r}")
    for t in read["timeline"]: chk(t["quote"], "timeline")
    for a in read["arcs"]: chk(a["trigger_quote"], "arc.trigger"); chk(a["end_state_quote"], "arc.end")
    fi = read["final_intent"]; chk(fi["quote"], "final_intent")
    if fi["value"] not in INTENTS: errs.append(f"final_intent value {fi['value']!r} not allowed")
    for f in read["flags"]:
        c = f["code"]; chk(f["trigger_quote"], f"flag {c}.trigger"); chk(f["end_state_quote"], f"flag {c}.end")
        if c not in ARC_FLAGS | BEHAVIOUR: errs.append(f"flag {c}: unknown code")
        if f.get("risk") not in ("hold", "return", "both"): errs.append(f"flag {c}: risk must be hold|return|both")
        if f["severity"] not in ("LOW", "NORMAL", "HIGH"): errs.append(f"flag {c}: bad severity")
        if c in ARC_FLAGS and not any(a["arc"] in ("UNRESOLVED", "AGREED_AFTER_PUSH") and a["trigger_quote"] == f["trigger_quote"] for a in read["arcs"]):
            errs.append(f"flag {c}: no arc UNRESOLVED/AGREED_AFTER_PUSH with the same trigger_quote")
        if c == "verification_call_scripted" and f["severity"] != "HIGH": errs.append("verification_call_scripted must be HIGH")
    for p in read["positives"]: chk(p["quote"], f"positive {p['code']}")
    has_date = any(p["type"] == "delivery_date" for p in read.get("promises") or [])
    if read["order_confirmed_on_call"] == "YES" and not has_date and not any(f["code"] == "delivery_date_not_stated" for f in read["flags"]):
        errs.append("order confirmed but no delivery_date promise and no delivery_date_not_stated flag (Rule 6)")
    for p in read.get("promises") or []: chk(p["quote"], f"promise {p['type']}")
    if fi["value"] in ("WEAK", "WEAK_PUSHED"):
        if any(a["arc"] == "RESOLVED_BY_FARMER" and a["trigger_quote"] == fi["quote"] for a in read["arcs"]):
            errs.append(f"final_intent {fi['value']} rests on a trigger the farmer later resolved")
    if fi["value"] == "WEAK_PUSHED" and not any(a["arc"] in ("AGREED_AFTER_PUSH", "UNRESOLVED") for a in read["arcs"]):
        errs.append("WEAK_PUSHED needs an AGREED_AFTER_PUSH or UNRESOLVED arc")
    return errs
T = transcripts(); path = os.path.join(OUT, f"reads_{tag}.jsonl")
if "--validate-all" in sys.argv:
    bad = 0
    for l in open(path):
        r = json.loads(l); e = check(r["read"], T[r["call_id"]])
        if e: bad += 1; print(r["call_id"], "REJECTED"); [print(" -", x) for x in e]
    print(f"validated; {bad} problem reads"); sys.exit(1 if bad else 0)
cid, rp = sys.argv[1], sys.argv[2]
read = json.load(open(rp, encoding="utf-8")); errs = check(read, T[cid])
if errs: print("REJECTED"); [print(" -", e) for e in errs]; sys.exit(1)
prev = [json.loads(l) for l in open(path)] if os.path.exists(path) else []
ver, vok = prompt_version()
if not vok: print("PROMPT CHANGED: refusing to save"); sys.exit(2)
row = load_cohort_rows().get(cid, {})
day = str(row.get("first_in_transit", ""))[:10]
rec = {"call_id": cid, "day": day, "order_id": row.get("order_id"), "agent_id": row.get("agent_id"), "entered_by_id": row.get("entered_by_id"),
       "source": row.get("source"), "match": row.get("match"), "transcript_hash": transcript_hash(row.get("transcript", [])),
       "prompt_version": ver, "read": read}
prev = [p for p in prev if p["call_id"] != cid] + [rec]
open(path, "w", encoding="utf-8").write("\n".join(json.dumps(p, ensure_ascii=False) for p in prev) + "\n")
print(f"SAVED {cid}: {len(read['flags'])} flags, {len(read['positives'])} positives")
