"""Save Claude's reads. Reads JSON list on stdin. Every quote must be an exact substring of ONE turn of that call.
  /usr/bin/python3 -I scripts/save_reads.py output/day_2026-10-14.json output/reads_2026-10-14.jsonl < batch.json"""
import json, sys, re
day, out = sys.argv[1], sys.argv[2]
calls = json.load(open(day)); reads = json.load(sys.stdin)
KIND = {"sales_pitch","inbound_query","complaint","order_followup","order_confirmation","inbound_order_change","delivery_followup","advisory","b2b_dealer","no_conversation","other"}
OUTC = {"sold_in_call","leaning_yes","will_call_back","objection_price","lost_blocker","no_sale_stock_gap","no_interest","no_sale_advisory","unresolved_complaint","not_a_farmer","unclear","no_conversation"}
PT = {"water_shortage","excess_rain","seed_quality","low_yield","stock","disease","pest","weed","nutrition","input_quality","delivery","promise_not_kept","other"}
ST = {"money","trust","water","weather","market_price","too_many_calls","labour"}
norm = lambda s: re.sub(r"\s+", " ", (s or "").strip().lower())
done = set()
try: done = {json.loads(l)["idx"] for l in open(out)}
except FileNotFoundError: pass
bad = 0; ok = 0
with open(out, "a") as f:
    for r in reads:
        c = calls[r["idx"]]
        if r["idx"] in done: print("skip (already saved)", r["idx"]); continue
        errs = []
        if r.get("kind") not in KIND: errs.append("kind=" + str(r.get("kind")))
        if r.get("outcome") not in OUTC: errs.append("outcome=" + str(r.get("outcome")))
        errs += ["problem type " + str(x.get("type")) for x in r.get("problems", []) if x.get("type") not in PT]
        errs += ["stress theme " + str(x.get("theme")) for x in r.get("stress", []) if x.get("theme") not in ST]
        if errs: print("BAD VALUE idx", r["idx"], errs); bad += 1; continue
        turns = [norm(t[1]) for t in c["transcript"]]
        qs = [r.get("quote")] + [x.get("quote") for k in ("problems", "stress", "asked") for x in r.get(k, [])]
        miss = [q for q in qs if q and not any(norm(q) in t for t in turns)]
        if miss: print("QUOTE NOT FOUND idx", r["idx"], miss); bad += 1; continue
        r["call_id"] = c["call_id"]; r["direction"] = c["direction"]; r["duration_sec"] = c["duration_sec"]
        r["order_after_call"] = [{"source": o["source"], "items": o["items"]} for o in c["orders_after_call"]]
        f.write(json.dumps(r, ensure_ascii=False) + "\n"); ok += 1
print("saved", ok, "rejected", bad)
