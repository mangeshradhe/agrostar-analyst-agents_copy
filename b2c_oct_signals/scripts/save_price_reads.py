"""Save Claude's price reads. Reads a JSON list on stdin. Every quote must be an exact substring of ONE turn of that call.
  /usr/bin/python3 -I scripts/save_price_reads.py output/price/price_00.json output/price_reads/price_00.jsonl < batch.json
Records whose idx is already saved are skipped. Nothing is guessed here: this only checks the record against the call."""
import json, sys, re
shard, out = sys.argv[1], sys.argv[2]
calls = json.load(open(shard)); reads = json.load(sys.stdin)
TALK = {"none", "mentioned", "discussed"}
UNIT = {"per_kg", "per_packet", "per_bag", "per_piece", "per_acre", "per_litre", "total_order", "other", None}
RESP = {"no_change", "discount_given", "offer_pitched", "price_check_promised", "none"}
VIEW = {"too_costly", "cheaper_elsewhere", "wants_discount", "accepts", "just_asking", "unclear"}
REASON = {"main", "part", "not"}
AFTER = {"bought", "agreed_later", "declined", "undecided", "unclear"}
WHO = {"local shop", "another company", "market", "neighbour", "other", None}
norm = lambda s: re.sub(r"\s+", " ", (s or "").strip().lower())
done = set()
try: done = {json.loads(l)["idx"] for l in open(out)}
except FileNotFoundError: pass
ok = bad = 0
with open(out, "a") as f:
    for r in reads:
        if not isinstance(r.get("idx"), int) or not 0 <= r["idx"] < len(calls): print("BAD idx", r.get("idx")); bad += 1; continue
        if r["idx"] in done: print("skip (already saved)", r["idx"]); continue
        c = calls[r["idx"]]; turns = [norm(t[1]) for t in c["transcript"]]; errs = []
        if r.get("price_talk") not in TALK: errs.append("price_talk=" + str(r.get("price_talk")))
        if r.get("price_is_reason") not in REASON: errs.append("price_is_reason=" + str(r.get("price_is_reason")))
        if r.get("after_price_talk") not in AFTER: errs.append("after_price_talk=" + str(r.get("after_price_talk")))
        items = r.get("items")
        if not isinstance(items, list): errs.append("items must be a list"); items = []
        if r.get("price_talk") == "none" and items: errs.append("price_talk none but items given")
        for k, it in enumerate(items):
            if not it.get("product"): errs.append(f"item {k}: product missing")
            if it.get("agent_response") not in RESP: errs.append(f"item {k}: agent_response={it.get('agent_response')}")
            if it.get("farmer_view") not in VIEW: errs.append(f"item {k}: farmer_view={it.get('farmer_view')}")
            if not isinstance(it.get("discount_asked"), bool): errs.append(f"item {k}: discount_asked must be true/false")
            for key in ("quoted", "expected", "other_seller"):
                p = it.get(key)
                if p is None: continue
                if not isinstance(p, dict): errs.append(f"item {k}.{key}: must be an object or null"); continue
                a = p.get("amount")
                if a is not None and (isinstance(a, bool) or not isinstance(a, (int, float)) or a <= 0): errs.append(f"item {k}.{key}: amount must be a positive number or null")
                if p.get("unit") not in UNIT: errs.append(f"item {k}.{key}: unit={p.get('unit')}")
                if key == "other_seller" and p.get("who") not in WHO: errs.append(f"item {k}.other_seller: who={p.get('who')}")
                q = p.get("quote") or ""
                if a is not None and not q: errs.append(f"item {k}.{key}: amount given without an exact quote")
                if q and not any(norm(q) in t for t in turns): errs.append(f"item {k}.{key}: QUOTE NOT FOUND: {q[:50]}")
        if errs: print("REJECTED idx", r["idx"], errs); bad += 1; continue
        r["call_id"] = c["call_id"]; r["read_day"] = c.get("read_day")
        f.write(json.dumps(r, ensure_ascii=False) + "\n"); ok += 1
print("saved", ok, "rejected", bad)
