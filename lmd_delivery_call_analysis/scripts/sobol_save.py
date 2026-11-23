"""Save reads (one JSON object per line on stdin) to output/sobol_reads.jsonl after validating.
Required: call_id, lang, delivery_promise, receiver, intent, concerns, agent_promised, quote. Optional: confidence, note.
The quote must appear verbatim in the transcript (whitespace-normalised). Bad lines go to sobol_reads_rejected.jsonl.
Usage: /usr/bin/python3 scripts/sobol_save.py <<'E' ... E"""
import json, os, re, sys
B = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
O = os.path.join(B, "output")
samp = {r["call_id"] for r in json.load(open(os.path.join(O, "sobol_sample_600.json")))["sample"]}
tr = {r["call_id"]: r["transcript"] for r in json.load(open(os.path.join(O, "lmd_sales_calls.json"))) if r.get("transcript")}
norm = lambda s: re.sub(r"\s+", " ", s).strip()
INTENT = {"strong", "moderate", "weak", "unclear"}; RECV = {"farmer", "family", "other", "not_discussed", "unclear"}
req = ["call_id", "lang", "delivery_promise", "receiver", "intent", "concerns", "agent_promised", "quote"]
rp = os.path.join(O, "sobol_reads.jsonl"); xp = os.path.join(O, "sobol_reads_rejected.jsonl")
done = {json.loads(l)["call_id"] for l in open(rp, encoding="utf-8")} if os.path.exists(rp) else set()
ok = bad = 0
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try: r = json.loads(line)
    except Exception as e:
        open(xp, "a").write(json.dumps({"err": f"bad json: {e}", "line": line[:200]}) + "\n"); bad += 1; continue
    err = [f"missing {k}" for k in req if k not in r]
    if not err:
        if r["call_id"] not in samp: err.append("not in sample")
        if r["call_id"] in done: err.append("already saved")
        if r["intent"] not in INTENT: err.append("intent value")
        if r["receiver"] not in RECV: err.append("receiver value")
        if not isinstance(r["concerns"], list): err.append("concerns must be list")
        text = norm(" ".join(x for _, x in tr.get(r["call_id"], [])))
        if norm(r["quote"]) not in text: err.append("quote not verbatim")
    if err:
        open(xp, "a", encoding="utf-8").write(json.dumps({"call_id": r.get("call_id"), "err": err}, ensure_ascii=False) + "\n"); bad += 1
    else:
        open(rp, "a", encoding="utf-8").write(json.dumps(r, ensure_ascii=False) + "\n"); done.add(r["call_id"]); ok += 1
print(f"saved {ok}, rejected {bad}, total saved {len(done)}/600")
