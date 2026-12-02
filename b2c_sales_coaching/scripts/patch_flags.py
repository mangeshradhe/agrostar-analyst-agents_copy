"""Apply audit decisions (output/audit_v1_1_decisions.txt) to output/reads_daily.jsonl, then re-validate every read.
Line format: call_id|code:action[,code:action...]   action = drop | sev=LOW|NORMAL|HIGH | relabel=NEW_CODE
Call-level: _call:confirm=UNCLEAR  and  _call:promise=<exact quote of the agent's delivery statement>
Only edits what the audit decided; never invents quotes. Idempotent from the v1.0 backup."""
import json, sys, os, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import OUT, prompt_version
import importlib.util
spec = importlib.util.spec_from_file_location("save_read_mod", os.path.join(os.path.dirname(os.path.abspath(__file__)), "save_read.py"))
src = open(spec.origin).read().split("T = transcripts()")[0]
ns = {"__file__": spec.origin, "sys": sys}; sys.argv = [sys.argv[0]]
exec(compile(src, "save_read_head", "exec"), ns)
check, T = ns["check"], ns["transcripts"]()
dec = collections.defaultdict(list)
for l in open(os.path.join(OUT, "audit_v1_1_decisions.txt")):
    if "|" in l:
        cid, ops = l.strip().split("|", 1); dec[cid] += ops.split(",")
ver, ok = prompt_version(); assert ok and ver == "v1.1", (ver, ok)
rows = [json.loads(l) for l in open(os.path.join(OUT, "reads_daily.v1_0_backup.jsonl"))]
out, bad, stats = [], 0, collections.Counter()
for r in rows:
    rd = r["read"]
    if r["day"] in ("2026-10-01", "2026-10-02", "2026-10-03"):
        r["audited_from"] = r["prompt_version"]; r["prompt_version"] = ver
        for op in dec.get(r["call_id"], []):
            code, act = op.split(":", 1)
            if code == "_call":
                k, v = act.split("=", 1)
                if k == "confirm": rd["order_confirmed_on_call"] = v
                elif k == "promise":
                    rd.setdefault("promises", []).append({"type": "delivery_date", "what": "Agent stated the delivery time", "quote": v})
                continue
            fl = [f for f in rd["flags"] if f["code"] == code]
            if not fl: print("NO SUCH FLAG", r["call_id"], op); continue
            if act == "drop": rd["flags"] = [f for f in rd["flags"] if f["code"] != code]; stats["drop"] += 1
            elif act.startswith("sev="): [f.__setitem__("severity", act[4:]) for f in fl]; stats["sev"] += 1
            elif act.startswith("relabel="): [f.__setitem__("code", act[8:]) for f in fl]; stats["relabel"] += 1
        e = check(rd, T[r["call_id"]])
        if e: bad += 1; print(r["call_id"], "REJECTED", e)
    out.append(r)
if bad: print(bad, "problem reads; nothing written"); sys.exit(1)
open(os.path.join(OUT, "reads_daily.jsonl"), "w", encoding="utf-8").write("\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n")
print("patched", dict(stats), "reads", len(out))
