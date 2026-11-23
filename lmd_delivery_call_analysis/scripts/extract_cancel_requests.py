"""
Cancellation-request study (Oct 2026): for every `cancellation_requested` event in
delivery_shippingpackagestatushistory, was there an LMD call to the farmer around it, and
what was said?

Pulls five datasets into output/cancel_requests/ :

1. events.json     -- every cancellation_requested row in the month, with order_id,
                      package prefix, partner (to_franchise_id) and who logged it.
2. history.json    -- full status history of every package on those orders (what
                      happened after the request: cancelled? delivered? returned?).
3. call_log.json   -- every LMD call in intelliphone_calls_insights on any package of
                      those orders (answered or not). Encrypted number columns are not pulled.
4. audits.json     -- lmd_call_audits rows (success only) on those packages: LLM summary,
                      outcome, reason codes.
5. transcripts.json -- llm_transcripts.lmd_transcription_data for those audited calls (the
                      prod_agroex_db_views copy had only 23 of 5,035; this one has 95%).
Then fetch recording_uploaded_ist.json (S3 Last-Modified per audit, = call end + 3.3 min)
with `--recording-times`, and run analyze_cancel_requests.py.

Grain reminder (CLAUDE.md): roll up to order_id. Calls are matched at ORDER level --
a call on any package of the order counts.

Usage:
  /usr/bin/python3 scripts/extract_cancel_requests.py            # run
  /usr/bin/python3 scripts/extract_cancel_requests.py --dry-run  # bytes only
"""
import datetime
import json
import os
import sys

from google.cloud import bigquery

PROJECT_ID = "agrostar-data"
MONTH_START = "2026-10-01"
MONTH_END = "2026-11-01"
CALLS_FROM = "2026-09-01"  # orders cancelled in Oct can have calls from late Sep

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE, "output", "cancel_requests")

EVENT_PKGS = f"""
  SELECT DISTINCT h.package_id
  FROM `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory` h
  WHERE h.delivery_status = 'cancellation_requested'
    AND h.created_on >= '{MONTH_START}' AND h.created_on < '{MONTH_END}'
"""

ORDER_PKGS = f"""
  SELECT p.code AS package_id, p.order_id
  FROM `agrostar-data.prod_db_views.delivery_shippingpackage` p
  WHERE p.order_id IN (
    SELECT p2.order_id FROM `agrostar-data.prod_db_views.delivery_shippingpackage` p2
    WHERE p2.code IN ({EVENT_PKGS}))
"""

QUERIES = {
    "events": f"""
SELECT h.id, h.package_id, p.order_id, h.created_on, h.by_user, h.platform, h.channel,
       h.reason, h.comment, p.to_franchise_id, p.delivery_status AS current_status
FROM `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory` h
LEFT JOIN `agrostar-data.prod_db_views.delivery_shippingpackage` p ON p.code = h.package_id
WHERE h.delivery_status = 'cancellation_requested'
  AND h.created_on >= '{MONTH_START}' AND h.created_on < '{MONTH_END}'
""",
    "history": f"""
WITH op AS ({ORDER_PKGS})
SELECT h.package_id, op.order_id, h.delivery_status, h.created_on, h.by_user, h.platform,
       h.channel, h.reason, h.comment
FROM `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory` h
JOIN op ON op.package_id = h.package_id
""",
    "call_log": f"""
WITH op AS ({ORDER_PKGS})
SELECT c.obj_id, c.packageId AS package_id, c.orderId AS log_order_id, op.order_id,
       c.createdOn, c.startTime, c.endTime, c.duration, c.conversationDuration,
       c.Caller_Duration, c.Call_Type, c.Caller_Status_Detail, c.Destination_Status_Detail,
       c.franchiseName, c.Recording
FROM `agrostar-data.prod_agroex_db_views.intelliphone_calls_insights` c
JOIN op ON op.package_id = c.packageId
WHERE c.createdOn >= TIMESTAMP('{CALLS_FROM}')
""",
    "audits": f"""
WITH op AS ({ORDER_PKGS})
SELECT a.call_id, a.package_id, op.order_id, a.created_at, a.meta_data_call_duration,
       a.meta_data_hangup_cause, a.meta_data_recording_url, a.call_type, a.language_detected,
       a.overall_call_sentiment, a.call_outcome, a.farmer_willing_to_accept_delivery,
       a.farmer_denied_cancellation_otp, a.action_type, a.action_initiated_by,
       a.reason_category_known, a.reason_category_unknown, a.ai_delivery_summary,
       a.ai_conflict_detected, a.ai_conflict_summary, a.ai_next_action,
       a.amount_mismatch_reported_by_farmer, a.farmer_requested_additional_discount
FROM `agrostar-data.prod_agroex_db_views.lmd_call_audits` a
JOIN op ON op.package_id = a.package_id
WHERE a.processing_status = 'success'
""",
    "transcripts": f"""
WITH op AS ({ORDER_PKGS}),
ac AS (
  SELECT DISTINCT a.call_id
  FROM `agrostar-data.prod_agroex_db_views.lmd_call_audits` a
  JOIN op ON op.package_id = a.package_id
  WHERE a.processing_status = 'success')
SELECT t.call_id, t.transcription, t.created_at
FROM `agrostar-data.llm_transcripts.lmd_transcription_data` t
JOIN ac ON ac.call_id = t.call_id
""",
}


def _json_default(obj):
    if isinstance(obj, datetime.datetime):
        return obj.isoformat(timespec="milliseconds")
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return str(obj)


def fetch_recording_times():
    # lmd_call_audits has no call time; the recording's S3 upload lands ~3.3 min after
    # call end (checked against the call log). HEAD only -- no audio is downloaded.
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor
    from email.utils import parsedate_to_datetime
    with open(os.path.join(OUT_DIR, "audits.json"), encoding="utf-8") as f:
        audits = json.load(f)

    def head(a):
        try:
            req = urllib.request.Request(a["meta_data_recording_url"], method="HEAD")
            lm = parsedate_to_datetime(urllib.request.urlopen(req, timeout=20).headers["Last-Modified"])
            return a["call_id"], (lm.replace(tzinfo=None) + datetime.timedelta(hours=5, minutes=30)).isoformat()
        except Exception:
            return a["call_id"], None

    with ThreadPoolExecutor(24) as ex:
        res = dict(ex.map(head, audits))
    with open(os.path.join(OUT_DIR, "recording_uploaded_ist.json"), "w") as f:
        json.dump(res, f)
    print(f"Recording times: {sum(1 for v in res.values() if v):,} of {len(res):,}")


def main():
    if "--recording-times" in sys.argv:
        fetch_recording_times()
        return
    dry = "--dry-run" in sys.argv
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    bq = bigquery.Client(project=PROJECT_ID)
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, q in QUERIES.items():
        if only and name not in only:
            continue
        if dry:
            job = bq.query(q, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False))
            print(f"{name}: {job.total_bytes_processed / 1e6:,.1f} MB")
            continue
        rows = [dict(r.items()) for r in bq.query(q).result()]
        path = os.path.join(OUT_DIR, f"{name}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f, default=_json_default, ensure_ascii=False, separators=(",", ":"))
        print(f"Wrote {path} ({len(rows):,} rows)")
    if not dry and not only:
        with open(os.path.join(OUT_DIR, "extract_meta.json"), "w") as f:
            json.dump({"extracted_at_utc": datetime.datetime.now(datetime.timezone.utc)
                       .isoformat(timespec="seconds")}, f)


if __name__ == "__main__":
    main()
