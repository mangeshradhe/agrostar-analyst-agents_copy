"""Writing aid: expand compact reads (one JSON per line) into the full v1.0 schema and save each through save_read.py
(same quote and consistency checks). Formats only; never decides anything.
Compact keys: id, tl=[[turn,"A|F",event,quote]], arcs=[[topic,arc,trig,end]], cf=YES|NO|UNCLEAR, fi=[value,quote],
 fl=[[code,sev,risk,did,trig,end]], ps=[[code,did,quote]], pr=[[type,what,quote]], st=story, nt=notable|null, rl=[lang,quality,conf]
  /usr/bin/python3 -W ignore scripts/save_compact.py reads.jsonl
"""
import json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
for line in open(sys.argv[1], encoding="utf-8"):
    line = line.strip()
    if not line: continue
    c = json.loads(line)
    full = {"timeline": [{"turn": f"[{t[0]}]", "who": "AGENT" if t[1] == "A" else "FARMER", "event": t[2], "quote": t[3]} for t in c["tl"]],
            "arcs": [{"topic": a[0], "arc": a[1], "trigger_quote": a[2], "end_state_quote": a[3]} for a in c.get("arcs", [])],
            "order_confirmed_on_call": c["cf"], "final_intent": {"value": c["fi"][0], "quote": c["fi"][1]},
            "flags": [{"code": f[0], "severity": f[1], "risk": f[2], "what_agent_did": f[3], "trigger_quote": f[4], "end_state_quote": f[5]} for f in c.get("fl", [])],
            "positives": [{"code": p[0], "what_agent_did": p[1], "quote": p[2]} for p in c.get("ps", [])],
            "promises": [{"type": p[0], "what": p[1], "quote": p[2]} for p in c.get("pr", [])],
            "story": c["st"], "other_notable": c.get("nt"),
            "reliability": {"language": c["rl"][0], "transcript_quality": c["rl"][1], "confidence": c["rl"][2]}}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(full, f, ensure_ascii=False); name = f.name
    r = subprocess.run([sys.executable, "-W", "ignore", os.path.join(HERE, "save_read.py"), c["id"], name], capture_output=True, text=True)
    out = "\n".join(l for l in (r.stdout + r.stderr).splitlines() if "warn" not in l.lower() and l.strip())
    print(out); os.unlink(name)
