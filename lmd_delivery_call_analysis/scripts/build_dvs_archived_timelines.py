"""
Timelines for DVS orders archived after in-transit with a cancellation request (delivery_cancellationrequest),
where the LMD call before the request said the farmer wanted delivery or asked for a later date,
and the order is NOT already in output/saved_orders/ or output/later_orders/ (those were read before).

DVS post-dispatch cancels live in delivery_cancellationrequest(+history), not the package status history,
so each request-history row is added to the timeline as what="CREQ". Request times are IST wall-clock
(stored with a misleading +00:00 label, same as every other table here) - do NOT shift them.

Reads output/partner_funnel/*.json (+ archived_cancel_orders.json from extract_dvs_cancellation_requests.py);
writes output/dvs_archived/timelines.json + timelines.txt (same shape as build_saved_order_timelines.py).
Usage: python3 scripts/build_dvs_archived_timelines.py
"""
import collections as C
import json
import os
import re
from datetime import datetime as D

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(BASE, "output", "partner_funnel")
OUT = os.path.join(BASE, "output", "dvs_archived")
os.makedirs(OUT, exist_ok=True)
SAID = ("Farmer wanted delivery", "Farmer asked for later")


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def P(s):
    return D.fromisoformat(str(s)[:19]) if s else None


arch = {x["order"]: x for x in load(os.path.join(SRC, "archived_cancel_orders.json")) if x["said"] in SAID}
done = set()
for folder in ("saved_orders", "later_orders"):
    done |= {o["order_id"] for o in load(os.path.join(BASE, "output", folder, "timelines.json"))}
ids = sorted(set(arch) - done)

pk = [p for p in load(os.path.join(SRC, "packages.json")) if p["order_id"] in set(ids)]
po = {p["package_id"]: p["order_id"] for p in pk}
meta = {p["order_id"]: p for p in pk}
rect = load(os.path.join(SRC, "recording_times.json"))
rows, logs, req_at = C.defaultdict(list), C.defaultdict(list), C.defaultdict(list)
for h in load(os.path.join(SRC, "history.json")):
    if h["package_id"] in po:
        rows[po[h["package_id"]]].append((P(h["created_on"]), "STATUS", f'{h["delivery_status"]} [{h["platform"]}/{h["channel"]}]'
                                          + (f' reason="{h["reason"]}"' if h["reason"] else "")))
for a in load(os.path.join(SRC, "audits.json")):
    if a["package_id"] in po and not a["to_saathi"]:
        end = P(a["call_end"]) or P(rect.get(a["call_id"]))
        rows[po[a["package_id"]]].append((end or D(1900, 1, 1), "CALL",
                                          f'{a["call_outcome"]} by={a["action_initiated_by"]} date={a["delivery_date"] or "-"}'
                                          f' alt={a["alternate_delivery_date"] or "-"} dur={a["dur_s"]}s :: {a["summary"]}'))
for l in load(os.path.join(SRC, "call_log.json")):
    if l["package_id"] in po:
        logs[po[l["package_id"]]].append(l)
CR = load(os.path.join(SRC, "cancellation_requests.json"))
rid = re.compile(r"'id': '([0-9a-f-]{36})'")
id_text = {}          # reason id -> English text, from rows where the text survived the export
for r in CR:
    m = rid.search(r["reason"] or "")
    if m and r["comment"] and not set(r["comment"]) <= {"?", " "}:
        id_text.setdefault(m.group(1), r["comment"].strip())
for r in CR:
    if r["package_id"] in po:
        o, t = po[r["package_id"]], P(r["h_created"])
        reason = (r["comment"] or "").strip()
        if not reason or set(reason) <= {"?", " "}:       # Gujarati/Hindi text lost in the export: use the reason id
            m = rid.search(r["reason"] or "")
            reason = id_text.get(m.group(1), "(reason text unreadable)") if m else ""
        rows[o].append((t, "CREQ", f'{r["h_status"]} [{r["platform"]}] otp={r["has_otp"]} ticket={r["has_ticket"]}'
                                   + (f' reason="{reason}"' if reason else "")))
        if r["h_status"] in ("draft", "requested"):
            req_at[o].append((r["h_status"] != "requested", t))   # prefer the first "requested" row

out, lines = [], []
for oid in ids:
    m, a = meta[oid], arch[oid]
    tl, seen = [], set()
    for t, k, d in sorted(rows[oid], key=lambda r: r[0]):
        if k != "CALL" and (t, k, d) in seen:
            continue
        seen.add((t, k, d))
        tl.append({"at": str(t), "what": k, "detail": d})
    flagged = str(min(req_at[oid])[1])
    dials = len(logs[oid])
    talk = sum(1 for l in logs[oid] if (l["conversationDuration"] or 0) > 0)
    out.append({"order_id": oid, "type": m["pkg_type"], "partner": m["to_franchise_id"], "state": m["state"],
                "flagged_request_at": [flagged], "dials": dials, "dials_talk": talk,
                "audits": sum(1 for x in tl if x["what"] == "CALL"),
                "lmd_call_said": a["said"], "request_status": a["status"], "request_path": a["path"], "timeline": tl})
    lines.append(f'#{len(out) - 1} === {oid} {m["pkg_type"]} partner={m["to_franchise_id"]} dials={dials} talk={talk} '
                 f'said="{a["said"]}" req={a["status"]}/{a["path"]} flagged={flagged[5:16]}')
    lines += [f'  {x["at"][5:16]} {x["what"]:6} {x["detail"]}' for x in tl]

with open(os.path.join(OUT, "timelines.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
with open(os.path.join(OUT, "timelines.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print(len(out), "orders;", sum(o["audits"] for o in out), "audited calls;", len(done & set(arch)), "already read elsewhere")
