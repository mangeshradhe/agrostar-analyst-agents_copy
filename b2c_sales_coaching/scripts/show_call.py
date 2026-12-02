"""Print one call for reading: numbered turns + order bill. Nothing else (no outcome, no AI summary)."""
import json, sys, glob
f = sorted(glob.glob(__file__.rsplit("/",2)[0] + "/output/cohort_*.json"))[-1] if len(sys.argv) < 3 else sys.argv[2]
rows = [r for r in json.load(open(f, encoding="utf-8")) if r["match"] == "matched" and r["transcript"]]
i = int(sys.argv[1])
if i == -1:
    for k, r in enumerate(rows): print(k, r["call_id"], len(r["transcript"]), "turns", sum(len(t[1]) for t in r["transcript"]), "chars")
    sys.exit()
r = rows[i]
print(f"#{i} call_id={r['call_id']}  duration={r['duration_sec']}s")
print("BILL:", json.dumps(r["bill"], ensure_ascii=False))
for n, (who, text) in enumerate(r["transcript"], 1):
    print(f"[{n}] {who}: {text}")
