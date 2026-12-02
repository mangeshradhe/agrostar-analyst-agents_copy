"""Fetch the B2C coaching cohort: MH call-centre orders (CSRMH/APPMH) whose FIRST in_transit date is the given day
(default T-2), plus their sales call and transcript. Fetch only -- no judging (Claude reads in chat).

  /usr/bin/python3 -W ignore scripts/fetch_cohort.py --dry-run          # cost check for T-2
  /usr/bin/python3 -W ignore scripts/fetch_cohort.py                    # T-2 (today minus 2 days)
  /usr/bin/python3 -W ignore scripts/fetch_cohort.py --date 2026-10-04
  /usr/bin/python3 -W ignore scripts/fetch_cohort.py --from 2026-10-01 --to 2026-10-04 --sample 40   # calibration use
Writes output/cohort_<from>_<to>.json (gitignored: PII) and appends a line to output/daily_runs.jsonl.
Order dispatch = earliest in_transit across the order's packages, looked up over a 30-day window so an earlier
dispatch is never missed (fixes the v0 query, which only saw rows from the start date)."""
import argparse, datetime, json, os, sys
from google.cloud import bigquery
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import OUT, t_minus_2, cohort_path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lmd_delivery_call_analysis", "scripts"))
from extract_lmd_data import pick_sales_calls, _json_default  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--date"); ap.add_argument("--from", dest="d0"); ap.add_argument("--to", dest="d1")
ap.add_argument("--sample", type=int, default=0, help="deterministic sample of N orders (0 = all)")
ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()
if a.date: a.d0 = a.d1 = a.date
if not a.d0: a.d0 = a.d1 = t_minus_2()
a.d1 = a.d1 or a.d0
lookback = (datetime.date.fromisoformat(a.d0) - datetime.timedelta(days=30)).isoformat()

COHORT = f"""
WITH it AS (
  SELECT p.order_id, MIN(h.created_on) AS first_in_transit
  FROM `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory` h
  JOIN `agrostar-data.prod_db_views.delivery_shippingpackage` p ON p.code = h.package_id
  WHERE LOWER(h.delivery_status) = 'in_transit' AND h.created_on >= TIMESTAMP '{lookback}'
  GROUP BY 1
), coh AS (
  SELECT it.order_id, it.first_in_transit, m.sales_order_id, m.owner_id, m.created_on, m.confirmed_on, m.source,
         m.entered_by_id, m.confirmed_by_id, m.grand_total
  FROM it JOIN `agrostar-data.prod_db_views.order_management_order` m
    ON SAFE_CAST(REGEXP_EXTRACT(it.order_id, r'^[0-9]{{4}}([0-9]+)') AS INT64) = m.sales_order_id
  WHERE m.source IN ('CSRMH','APPMH')
    AND DATE(it.first_in_transit) BETWEEN DATE '{a.d0}' AND DATE '{a.d1}'
  {"ORDER BY FARM_FINGERPRINT(it.order_id) LIMIT %d" % a.sample if a.sample else ""}
), nums AS (
  SELECT c.order_id, c.created_on, CAST(mob AS STRING) AS mob
  FROM coh c JOIN `agrostar-data.replica_prod_db_views.csr_farmer` f ON f.farmer_id = c.owner_id,
  UNNEST([f.mobile_1, f.mobile_2, f.mobile_3]) mob WHERE mob IS NOT NULL
)
SELECT DISTINCT n.order_id, n.created_on AS order_created, d.meta_data_call_id AS call_id,
  d.meta_data_call_start_time AS call_start, d.meta_data_call_duration AS duration_sec,
  d.meta_data_call_direction AS direction, d.meta_data_agent_id AS agent_id,
  d.meta_data_recording_url AS recording_path,
  d.disposition_levels_level_1 AS disposition_1, d.disposition_levels_level_2 AS disposition_2,
  d.lead_interest AS lead_interest, d.ai_summary AS ai_summary
FROM nums n JOIN `agrostar-data.genesys_db_views.disposition_data` d
  ON RIGHT(d.meta_data_client_id, 10) = RIGHT(n.mob, 10)
 AND d.meta_data_call_start_time BETWEEN TIMESTAMP_SUB(n.created_on, INTERVAL 1 DAY) AND TIMESTAMP_ADD(n.created_on, INTERVAL 6 HOUR)
"""
COH_META = COHORT.rsplit("), nums AS", 1)[0] + ")\nSELECT * FROM coh"
# Transcripts: since 2026-11-02 prod_db_views.call_transcription_data is ONE ROW PER CALL with the turns nested in
# `transcription` (the old flat query in extract_lmd_data.SALES_TRANSCRIPT_QUERY fails). Filter call_start_time_utc to
# the span of the picked calls (1-day margin each side) so only those days are scanned.
TRANSCRIPTS = """SELECT t.call_id, x.speaker_type, x.start_time, x.transcript
FROM `agrostar-data.prod_db_views.call_transcription_data` t, UNNEST(t.transcription) x
WHERE t.call_start_time_utc >= TIMESTAMP_SUB(@t0, INTERVAL 1 DAY) AND t.call_start_time_utc < TIMESTAMP_ADD(@t1, INTERVAL 1 DAY)
  AND t.call_id IN UNNEST(@ids)
ORDER BY t.call_id, x.start_time"""
ITEMS = """SELECT m.sales_order_id, oi.item_name, oi.quantity, oi.total_price
FROM `agrostar-data.prod_db_views.order_management_orderitem` oi
JOIN `agrostar-data.prod_db_views.order_management_order` m ON m.sales_order_id = oi.order_id
WHERE m.sales_order_id IN UNNEST(@sids)"""

bq = bigquery.Client(project="agrostar-data")
def _ts(v):
    return v if isinstance(v, datetime.datetime) else datetime.datetime.fromisoformat(str(v).replace(" UTC", "+00:00"))

def _tr_cfg(ids, t0, t1, dry=False):
    return bigquery.QueryJobConfig(dry_run=dry, query_parameters=[
        bigquery.ArrayQueryParameter("ids", "STRING", ids), bigquery.ScalarQueryParameter("t0", "TIMESTAMP", t0),
        bigquery.ScalarQueryParameter("t1", "TIMESTAMP", t1)])

if a.dry_run:
    j = bq.query(COHORT, job_config=bigquery.QueryJobConfig(dry_run=True))
    print(f"day {a.d0}..{a.d1}: cohort+calls query would scan {j.total_bytes_processed/1e9:.1f} GB (the run repeats the cohort part once)")
    w0 = datetime.datetime.fromisoformat(lookback).replace(tzinfo=datetime.timezone.utc)
    w1 = datetime.datetime.fromisoformat(a.d1).replace(tzinfo=datetime.timezone.utc)
    j = bq.query(TRANSCRIPTS, job_config=_tr_cfg(["x"], w0, w1, dry=True))
    print(f"transcripts: at most {j.total_bytes_processed/1e9:.1f} GB (worst case = the whole 30-day lookback; the run scans only the days of the picked calls)")
    sys.exit()

meta = {r["order_id"]: dict(r.items()) for r in bq.query(COH_META).result()}
cands = [dict(r.items()) for r in bq.query(COHORT).result()]
picked = pick_sales_calls(cands)
ids = [p["call_id"] for p in picked.values()]
utter = []
if ids:
    starts = [_ts(p["call_start"]) for p in picked.values()]
    utter = [dict(r.items()) for r in bq.query(TRANSCRIPTS, job_config=_tr_cfg(ids, min(starts), max(starts))).result()]
by_call = {}
for u in utter:
    by_call.setdefault(u["call_id"], []).append([u["speaker_type"], u["transcript"], round(float(u["start_time"] or 0), 2)])
sids = [m["sales_order_id"] for m in meta.values()]
items = {}
if sids:
    for r in bq.query(ITEMS, job_config=bigquery.QueryJobConfig(query_parameters=[bigquery.ArrayQueryParameter("sids", "INT64", sids)])).result():
        items.setdefault(r["sales_order_id"], []).append({"item_name": r["item_name"], "quantity": r["quantity"], "total_price": r["total_price"]})
rows = []
for oid, m in meta.items():
    p = picked.get(oid)
    rows.append({"order_id": oid, "source": m["source"], "first_in_transit": m["first_in_transit"], "order_created": m["created_on"],
                 "entered_by_id": m["entered_by_id"], "confirmed_by_id": m["confirmed_by_id"], "grand_total": m["grand_total"],
                 "bill": items.get(m["sales_order_id"], []),
                 "call_id": p["call_id"] if p else None, "match": p["match"] if p else "no_call",
                 "gap_min": p["gap_min"] if p else None, "agent_id": p["agent_id"] if p else None,
                 "duration_sec": p["duration_sec"] if p else None, "recording_path": p.get("recording_path") if p else None, "transcript": by_call.get(p["call_id"], []) if p else []})
out = cohort_path(a.d0) if a.d0 == a.d1 and not a.sample else os.path.join(OUT, f"cohort_{a.d0}_{a.d1}.json")
os.makedirs(OUT, exist_ok=True)
json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, default=_json_default)
n = len(rows); mt = sum(r["match"] == "matched" for r in rows); pr = sum(r["match"] == "probable" for r in rows)
tr = sum(bool(r["transcript"]) for r in rows)
src = {s: sum(r["source"] == s for r in rows) for s in ("CSRMH", "APPMH")}
with open(os.path.join(OUT, "daily_runs.jsonl"), "a") as f:
    f.write(json.dumps({"from": a.d0, "to": a.d1, "run_at": datetime.datetime.now().isoformat(timespec="seconds"), "orders": n,
                        "matched": mt, "probable": pr, "no_call": n - mt - pr, "with_transcript": tr, "by_source": src}) + "\n")
print(f"{a.d0}..{a.d1}: {n} orders ({src}): {mt} matched, {pr} probable, {n-mt-pr} no call; {tr} with transcript -> {out}")
