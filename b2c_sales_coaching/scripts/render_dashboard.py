"""Render the coaching dashboard: reads + cohorts -> dashboard/coaching_dashboard.html (+ coaching_transcripts.js).
  /usr/bin/python3 -W ignore scripts/render_dashboard.py
Edit dashboard/template.html, not the output. Open the output directly in a browser on the office network
(NOT as a Claude Artifact: the sandbox blocks external audio). Counting and formatting only; no judging.
Phone numbers in text are masked; the recording path (its file name holds the farmer's number) is obfuscated."""
import base64, collections, datetime, glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import OUT, ROOT, load_reads, prompt_version, tier

DASH = os.path.join(ROOT, "dashboard")
_a = sys.argv[sys.argv.index("--from") + 1] if "--from" in sys.argv else "2026-10-01"
_b = sys.argv[sys.argv.index("--to") + 1] if "--to" in sys.argv else "2026-10-03"   # data window; days outside it are not shown
reads = [r for r in load_reads() if r.get("day") and _a <= r["day"] <= _b]
_n = collections.Counter(r["day"] for r in reads)
reads = [r for r in reads if _n[r["day"]] >= 10]   # a day with a few stray reads is not shown
ver, _ = prompt_version()
cohorts = {}
for f in sorted(glob.glob(os.path.join(OUT, "cohort_????-??-??_????-??-??.json"))):
    a, b = os.path.basename(f)[7:-5].split("_")
    if a == b: cohorts[a] = {r["call_id"]: r for r in json.load(open(f, encoding="utf-8")) if r.get("call_id")}, json.load(open(f, encoding="utf-8"))
days_with_reads = sorted({r["day"] for r in reads})
days = [d for d in sorted(cohorts) if d in days_with_reads]
PH = re.compile(r"\+?\d[\d\s\-]{8,}\d")
def mask(t): return PH.sub("[number]", t or "")
def nice(aid): return " ".join(x.capitalize() for x in str(aid).replace("_", ".").split(".") if x) if aid else "Unknown agent"

dstats = {}
for d in days:
    byid, rows = cohorts[d]
    readable = [r for r in rows if r["match"] == "matched" and r["transcript"]]
    dstats[d] = {"dispatched": len(rows), "matched": len({r["call_id"] for r in rows if r["match"] == "matched"}),   # unique calls: two orders can share one call "probable": sum(r["match"] == "probable" for r in rows),
                 "no_call": sum(r["match"] == "no_call" for r in rows), "readable": len({r["call_id"] for r in readable}),
                 "read": sum(1 for r in reads if r["day"] == d)}

def find_t(turns, quote):
    if not quote: return None
    for t in turns:
        if quote in t[1]: return t[2] if len(t) > 2 else None
    return None

calls, trs, agents = [], {}, {}
for r in reads:
    d = r["day"]
    if d not in cohorts: continue
    row = cohorts[d][0].get(r["call_id"])
    if not row: continue
    rd = r["read"]; turns = row["transcript"]
    path = row.get("recording_path")
    flags = [{"code": f["code"], "tier": tier(f["code"], f["severity"]), "sev": f["severity"], "risk": f["risk"], "did": f["what_agent_did"], "trig": f["trigger_quote"], "end": f["end_state_quote"],
              "tt": find_t(turns, f["trigger_quote"]), "te": find_t(turns, f["end_state_quote"])} for f in rd["flags"]]
    pos = [{"code": p["code"], "did": p["what_agent_did"], "q": p["quote"], "t": find_t(turns, p["quote"])} for p in rd["positives"]]
    dp = next((p["quote"] for p in (rd.get("promises") or []) if p["type"] == "delivery_date"), None)
    agent = r.get("agent_id") or row.get("agent_id")
    agents[agent or "unknown"] = nice(agent)
    calls.append({"id": r["call_id"], "day": d, "order": row["order_id"], "agent": agent or "unknown", "source": row["source"], "value": row.get("grand_total"),
                  "dur": row.get("duration_sec"), "items": [[i["item_name"], i["quantity"], i["total_price"]] for i in row.get("bill", [])],
                  "intent": rd["final_intent"]["value"], "conf": rd["reliability"]["confidence"], "story": rd.get("story"), "notable": rd.get("other_notable"),
                  "deliv": dp, "flags": flags, "pos": pos, "rp": base64.b64encode(path[::-1].encode()).decode() if path else None, "cal": r.get("origin") == "calibration"})
    trs[r["call_id"]] = [[("A" if t[0] == "owner" else "F"), mask(t[1]), t[2] if len(t) > 2 else None] for t in turns]

data = {"generated": datetime.datetime.now().isoformat(timespec="minutes"), "version": ver, "state": "Maharashtra", "sources": ["CSRMH", "APPMH"],
        "days": days, "dstats": dstats, "agents": agents, "calls": calls}
tpl = open(os.path.join(DASH, "template.html"), encoding="utf-8").read()
html = tpl.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
open(os.path.join(DASH, "coaching_dashboard.html"), "w", encoding="utf-8").write(html)
open(os.path.join(DASH, "coaching_transcripts.js"), "w", encoding="utf-8").write("window.__TR__=" + json.dumps(trs, ensure_ascii=False, separators=(",", ":")) + ";")
print(f"rendered {len(calls)} calls over {len(days)} days -> dashboard/coaching_dashboard.html (+ transcripts {os.path.getsize(os.path.join(DASH,'coaching_transcripts.js'))//1024} KB)")
