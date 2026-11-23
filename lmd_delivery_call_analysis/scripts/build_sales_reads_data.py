"""
Builds output/lmd_sales_reads_data.json for the Goals tab section "What farmers said on the sales call".

Inputs (local only): output/sobol_sample_600.json (who was sampled, slice, state, product, order)
                     output/sobol_reads.jsonl     (Claude's read of each sales call: intent, concerns, quote, note)

Tags are KEYWORD tags over each read's concerns + note (crude, directional) -- the dashboard says so.
Phone numbers are stripped from free text. Usage: /usr/bin/python3 scripts/build_sales_reads_data.py
"""
import json
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "output")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{9}(?!\d)")

# id, label, regex, signal? (False = flat across outcomes, shown under "not signals")
PATTERNS = [
    ("late", "Earlier order late, lost or wrong", r"earlier .*(never|not|late|cancel|empty|wrong|came|reach)|never came|never reached|not arrived|not yet delivered|stuck|wrong item|delayed|late", True),
    ("far", "Village not served / far drop point", r"not served|not on .*list|not in delivery|village.*not|km away|\d+(-\d+)? km|bus stand|drop point|nearby town|nearest served|other town|drop at|pickup at|pickup via|collect(s)? (it )?from|via relative|partner far|not covered|not found on", True),
    ("grew", "Agent grew the order / added items", r"wanted (only )?\d|agent (pushed|added|grew|turned|built|upgraded|upsold)|order grew|bundled|top-up|minimum|stretched|upsell|added", True),
    ("wait", "Farmer wants to wait / ask family / not ready", r"call back|call later|will call|said he will|call tomorrow|call me|decide later|ask(ed)? (his )?(son|brother|father|family|manager)|sowing in|not ready|no need|resting|not sowing|harvest|wait|try one|test first|trial", True),
    ("book", "Agent booked after refusal or hesitation", r"booked anyway|placed the order anyway|kept (saying|pushing)|refused|said no|declined|booked it|booked and|agent booked|confirmed it|confirmed the order", True),
    ("cash", "No cash now", r"no cash|no money|money tight|cash only after|salary|bank closed|cannot pay|no money now|not have money|only points|loan|instal", True),
    ("lmd", "Partner or delivery-boy friction (unreachable, calls too often, late call)", r"partner (unreachable|not answer|far)|unreachable|delivery boy|delivery partner|called (3|three) times|calls? (3|three) times a day|partner call", True),
    ("price", "Price haggling / different price told", r"price|haggl|cheaper|expensive|too high|rate|bill", False),
    ("points", "Wallet points / coupon / lucky draw talk", r"points|coupon|wallet|lucky draw|torch|gift|commission", False),
    ("agent", "Agent-initiated sales call", r"agent-initiated|agent called|agent rang", False),
]


def main():
    samp = {str(r["call_id"]): r for r in json.load(open(os.path.join(OUT, "sobol_sample_600.json"), encoding="utf-8"))["sample"]}
    reads = {}
    for line in open(os.path.join(OUT, "sobol_reads.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        reads[str(r["call_id"])] = r
    rows = []
    for cid, r in reads.items():
        s = samp.get(cid)
        if not s:
            continue
        txt = (" ".join(r.get("concerns", [])) + " " + r.get("note", "")).lower()
        tags = [pid for pid, _, rx, _ in PATTERNS if re.search(rx, txt)]
        rows.append({
            "id": cid, "order_id": s["order_id"], "seg": s["segment"], "slice": s["slice"], "intent": r["intent"],
            "state": s.get("state") or "", "product": s.get("product_group") or "", "value": int(s.get("order_value") or 0),
            "lang": r.get("lang", ""), "tags": tags,
            "quote": PHONE.sub("[number hidden]", r.get("quote", "")),
            "concerns": [PHONE.sub("[number hidden]", c) for c in r.get("concerns", [])],
            "note": PHONE.sub("[number hidden]", r.get("note", "")),
            "promise": PHONE.sub("[number hidden]", str(r.get("delivery_promise", ""))),
        })
    out = {"n": len(rows), "patterns": [{"id": a, "label": b, "signal": d} for a, b, _, d in PATTERNS], "reads": rows}
    with open(os.path.join(OUT, "lmd_sales_reads_data.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(len(rows), "reads,", os.path.getsize(os.path.join(OUT, "lmd_sales_reads_data.json")), "bytes")


if __name__ == "__main__":
    main()
