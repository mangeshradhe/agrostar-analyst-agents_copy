"""Reading aid for the v1.1 audit: prints a saved read's flags next to the transcript lines around each flag quote.
It only SHOWS text; every keep/drop decision is made by Claude reading it.
  audit_view.py <queue.json> <start> <end>"""
import json, re, sys, glob, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import OUT, load_reads
ids = json.load(open(sys.argv[1])); a, b = int(sys.argv[2]), int(sys.argv[3])
T = {r["call_id"]: r for f in glob.glob(OUT + "/cohort_*.json") for r in json.load(open(f, encoding="utf-8")) if r.get("call_id")}
R = {r["call_id"]: r for r in load_reads()}
DATE = re.compile(r"tarakh|tarikh|divas|ravivar|somavar|mangal|budhavar|shanivar|october|udya|parava|yeun jail|yetil|pohoch|bhetun|bhetel|yeil|delivery|lavakar", re.I)
def cut(s, n=230): return s if len(s) <= n else s[:n] + "…"
for cid in ids[a:b]:
    r = R[cid]; rd = r["read"]; tr = T[cid]["transcript"]; n = len(tr)
    print(f"\n===== {cid} day {r['day']} turns {n} confirmed={rd['order_confirmed_on_call']} intent={rd['final_intent']['value']} items={[i['item_name'][:22] for i in T[cid]['bill']][:3]}")
    print("story:", cut(rd.get("story") or "", 260))
    shown = set()
    for f in rd["flags"]:
        print(f"FLAG {f['code']} {f['severity']}: {cut(f['what_agent_did'], 200)}")
        for q in (f["trigger_quote"], f["end_state_quote"]):
            idx = next((i for i, t in enumerate(tr) if q in t[1]), None)
            if idx is None: continue
            for j in range(max(0, idx - 2), min(n, idx + 3)):
                if j in shown: continue
                shown.add(j); print(f"  [{j+1}] {'A' if tr[j][0]=='owner' else 'F'}: {cut(tr[j][1])}")
            print("  ..")
    if any(f["code"].startswith("delivery") for f in rd["flags"]) or any(p["type"] == "delivery_date" for p in rd.get("promises") or []):
        print("  -- date-ish lines:")
        k = 0
        for j, t in enumerate(tr):
            if j in shown or t[0] != "owner": continue
            if DATE.search(t[1]) and k < 10: k += 1; print(f"  [{j+1}] A: {cut(t[1], 150)}")
    print("  -- last turns:")
    for j in range(max(0, n - 3), n): print(f"  [{j+1}] {'A' if tr[j][0]=='owner' else 'F'}: {cut(tr[j][1], 150)}")
