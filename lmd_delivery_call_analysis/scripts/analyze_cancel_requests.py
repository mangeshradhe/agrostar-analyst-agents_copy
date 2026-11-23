"""
For every cancellation_requested event (1-25 Oct 2026): was there an LMD call to the
farmer around it, and what did the call audit say?

Inputs: output/cancel_requests/*.json from extract_cancel_requests.py, plus
recording_uploaded_ist.json (S3 Last-Modified of each audited recording, in IST).

Clock notes (checked 2026-10-27):
- status history, call log (intelliphone) and audits all store IST wall-clock time.
- lmd_call_audits has no call time; created_at lags the call by ~51 min median, days
  in the tail. The S3 upload of the recording lands 3.3 min after call end (21/25
  checked against the call log), so call end = upload - 3.3 min.
- The call log (intelliphone_calls_insights) stops on 15 Oct 11:05. After that only
  audited (connected, recorded) calls are visible; unanswered attempts are not.

Linked call = a call that ended up to 12 h before the request, or up to 15 min after
(clock noise). Requests are usually raised 0-3 min after the call.

Writes output/cancel_requests/event_table.json and prints the summary.
Usage: /usr/bin/python3 scripts/analyze_cancel_requests.py
"""
import collections as C
import json
import os
from datetime import datetime as D, timedelta as T

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(BASE, "output", "cancel_requests")
END = "2026-10-26"  # requests up to and including 25 Oct (user, 2026-10-27)
LOG_END = D(2026, 10, 15, 11, 0)
BEFORE_H, AFTER_MIN = 12, 15


def P(s):
    return D.fromisoformat(str(s)[:19].replace(" ", "T"))


def load(name):
    with open(os.path.join(DIR, name), encoding="utf-8") as f:
        return json.load(f)


def in_window(req_t, call_t):
    gap_h = (req_t - call_t).total_seconds() / 3600
    return -AFTER_MIN / 60 <= gap_h <= BEFORE_H


def main():
    reasons = load("reasons.json")
    events = [e for e in load("events.json") if e["created_on"] < END]
    rec = load("recording_uploaded_ist.json")
    tr = {t["call_id"]: t["transcription"] for t in load("transcripts.json")}

    audits = C.defaultdict(list)
    for a in load("audits.json"):
        if rec.get(a["call_id"]):
            a["call_end"] = P(rec[a["call_id"]]) - T(minutes=3.3)
            audits[a["order_id"]].append(a)
    logs = C.defaultdict(list)
    for c in load("call_log.json"):
        if c["startTime"]:
            c["call_end"] = P(c["endTime"] or c["startTime"])
            logs[c["order_id"]].append(c)

    rows = []
    for e in events:
        t = P(e["created_on"])
        la = sorted((a for a in audits[e["order_id"]] if in_window(t, a["call_end"])), key=lambda a: a["call_end"])
        ll = [c for c in logs[e["order_id"]] if in_window(t, c["call_end"])]
        if la:
            bucket = "connected_call_audited"
        elif ll:
            bucket = "call_tried_no_audit"
        else:
            bucket = "no_call_seen"
        last = la[-1] if la else None
        rows.append({
            "order_id": e["order_id"], "package_id": e["package_id"], "requested_at": e["created_on"][:19],
            "by_user": e["by_user"], "partner": e["to_franchise_id"], "reason": reasons.get(e["reason"], e["reason"]),
            "current_status": e["current_status"], "period": "1-15 Oct (call log)" if t < LOG_END else "15-25 Oct (audits only)",
            "bucket": bucket, "n_audited_calls": len(la), "n_log_calls": len(ll),
            "log_answered": sum(1 for c in ll if (c["conversationDuration"] or 0) > 0),
            "mins_after_call": round((t - last["call_end"]).total_seconds() / 60) if last else None,
            "call_id": last and last["call_id"], "call_duration": last and last["meta_data_call_duration"],
            "call_outcome": last and str(last["call_outcome"]).upper(),
            "action_initiated_by": last and last["action_initiated_by"],
            "audit_reason": last and last["reason_category_known"],
            "farmer_willing": last and last["farmer_willing_to_accept_delivery"],
            "denied_cancel_otp": last and last["farmer_denied_cancellation_otp"],
            "conflict": last and last["ai_conflict_detected"],
            "summary": last and last["ai_delivery_summary"],
            "has_transcript": bool(last and last["call_id"] in tr),
            "recording": last and last["meta_data_recording_url"],
        })
    with open(os.path.join(DIR, "event_table.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=0)

    def pct(n, d):
        return f"{n:,} ({100 * n / d:.0f}%)" if d else "0"

    n = len(rows)
    print(f"Requests 1-25 Oct: {n:,} on {len({r['order_id'] for r in rows}):,} orders")
    per_order = C.Counter(r["order_id"] for r in rows)
    print("Requests per order:", dict(sorted(C.Counter(per_order.values()).items())))
    print("\nBy period x bucket")
    for p in sorted({r["period"] for r in rows}):
        sub = [r for r in rows if r["period"] == p]
        print(f"  {p}: {len(sub):,}", {b: pct(v, len(sub)) for b, v in C.Counter(r["bucket"] for r in sub).most_common()})
    tried = [r for r in rows if r["bucket"] == "call_tried_no_audit"]
    print(f"  call_tried_no_audit with any answered log call: {sum(1 for r in tried if r['log_answered'])} of {len(tried)}")

    print("\nBy reason (partner's pick) -> bucket")
    for rs, cnt in C.Counter(r["reason"] for r in rows).most_common():
        sub = [r for r in rows if r["reason"] == rs]
        b = C.Counter(r["bucket"] for r in sub)
        print(f"  {rs:40s} {cnt:5,}  audited {pct(b['connected_call_audited'], cnt):>10}  tried {b['call_tried_no_audit']:4}  none {b['no_call_seen']:4}")

    aud = [r for r in rows if r["bucket"] == "connected_call_audited"]
    print(f"\nWhat the audited call says ({len(aud):,} requests)")
    for f in ["call_outcome", "action_initiated_by", "farmer_willing", "audit_reason", "denied_cancel_otp", "conflict"]:
        print(" ", f, {k: pct(v, len(aud)) for k, v in C.Counter(r[f] for r in aud).most_common(10)})
    print("\nReason x call outcome (audited)")
    for rs, cnt in C.Counter(r["reason"] for r in aud).most_common():
        sub = [r for r in aud if r["reason"] == rs]
        print(f"  {rs:40s} {cnt:5,}", {k: v for k, v in C.Counter(r["call_outcome"] for r in sub).most_common()})
    print("\nCurrent package status by bucket")
    for b in ["connected_call_audited", "call_tried_no_audit", "no_call_seen"]:
        sub = [r for r in rows if r["bucket"] == b]
        print(f"  {b}", dict(C.Counter(r["current_status"] for r in sub).most_common(6)))


if __name__ == "__main__":
    main()
