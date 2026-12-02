"""Fetch a fair random sample of one day's farmer calls plus transcripts. Fetch only -- Claude reads in chat.
Uses disposition_data ONLY for the call list (id, time, length, direction, agent, number). Its labels are never read.
  /usr/bin/python3 -W ignore scripts/fetch_day.py --date 2026-10-14 --n 50 --dry-run
Writes output/day_<date>.json (gitignored: customer data)."""
import argparse, json, os, datetime
from google.cloud import bigquery
ap = argparse.ArgumentParser()
ap.add_argument("--date", required=True); ap.add_argument("--n", type=int, default=50)
ap.add_argument("--min-sec", type=int, default=45); ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()
d0 = a.date; d1 = (datetime.date.fromisoformat(d0) + datetime.timedelta(days=1)).isoformat()
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "output")
CALLS = f"""
WITH c AS (
  SELECT meta_data_call_id AS call_id, ANY_VALUE(meta_data_call_start_time) AS call_start,
    ANY_VALUE(SAFE_CAST(meta_data_call_duration AS FLOAT64)) AS duration_sec,
    ANY_VALUE(meta_data_call_direction) AS direction, ANY_VALUE(meta_data_agent_id) AS agent_id,
    ANY_VALUE(RIGHT(meta_data_client_id, 10)) AS mob
  FROM `agrostar-data.genesys_db_views.disposition_data`
  WHERE meta_data_call_start_time >= TIMESTAMP '{d0}' AND meta_data_call_start_time < TIMESTAMP '{d1}'
  GROUP BY 1
  HAVING duration_sec >= {a.min_sec}
), f AS (
  SELECT farmer_id, RIGHT(CAST(mob AS STRING), 10) AS mob
  FROM `agrostar-data.replica_prod_db_views.csr_farmer`, UNNEST([mobile_1, mobile_2, mobile_3]) mob WHERE mob IS NOT NULL
)
SELECT c.*, ANY_VALUE(f.farmer_id) AS farmer_id FROM c JOIN f ON f.mob = c.mob
GROUP BY call_id, call_start, duration_sec, direction, agent_id, mob
ORDER BY FARM_FINGERPRINT(call_id) LIMIT {a.n}"""
# Transcripts: since 2026-11-02 prod_db_views.call_transcription_data is ONE ROW PER CALL with the turns nested in `transcription`.
# Filter call_start_time_utc (1-day margin each side) so only those days are scanned.
TRANS = f"""SELECT t.call_id, x.speaker_type, SAFE_CAST(x.start_time AS FLOAT64) AS t, x.transcript
FROM `agrostar-data.prod_db_views.call_transcription_data` t, UNNEST(t.transcription) x
WHERE t.call_start_time_utc >= TIMESTAMP_SUB(TIMESTAMP '{d0}', INTERVAL 1 DAY) AND t.call_start_time_utc < TIMESTAMP_ADD(TIMESTAMP '{d1}', INTERVAL 1 DAY)
  AND t.call_id IN UNNEST(@ids) ORDER BY call_id, t"""
ORD = f"""SELECT m.owner_id AS farmer_id, m.sales_order_id, m.created_on, m.source, m.grand_total
FROM `agrostar-data.prod_db_views.order_management_order` m
WHERE m.created_on >= TIMESTAMP '{d0}' AND m.created_on < TIMESTAMP_ADD(TIMESTAMP '{d1}', INTERVAL 1 DAY) AND m.owner_id IN UNNEST(@fids)"""
ITEMS = """SELECT oi.order_id AS sales_order_id, oi.item_name FROM `agrostar-data.prod_db_views.order_management_orderitem` oi WHERE oi.order_id IN UNNEST(@sids)"""
bq = bigquery.Client(project="agrostar-data")
if a.dry_run:
    j = bq.query(CALLS, job_config=bigquery.QueryJobConfig(dry_run=True)); print(f"calls {j.total_bytes_processed/1e9:.2f} GB")
    j = bq.query(TRANS.replace("@ids", "['x']"), job_config=bigquery.QueryJobConfig(dry_run=True)); print(f"transcripts {j.total_bytes_processed/1e9:.2f} GB")
    raise SystemExit
calls = [dict(r.items()) for r in bq.query(CALLS).result()]
ids = [c["call_id"] for c in calls]
utt = {}
for i in range(0, len(ids), 25):
    for r in bq.query(TRANS, job_config=bigquery.QueryJobConfig(query_parameters=[bigquery.ArrayQueryParameter("ids", "STRING", ids[i:i+25])])).result():
        utt.setdefault(r["call_id"], []).append([r["speaker_type"], r["transcript"], round(r["t"] or 0, 1)])
fids = list({c["farmer_id"] for c in calls})
ords = [dict(r.items()) for r in bq.query(ORD, job_config=bigquery.QueryJobConfig(query_parameters=[bigquery.ArrayQueryParameter("fids", "INT64", fids)])).result()]
items = {}
sids = [o["sales_order_id"] for o in ords]
if sids:
    for r in bq.query(ITEMS, job_config=bigquery.QueryJobConfig(query_parameters=[bigquery.ArrayQueryParameter("sids", "INT64", sids)])).result():
        items.setdefault(r["sales_order_id"], []).append(r["item_name"])
for c in calls:
    c["transcript"] = utt.get(c["call_id"], [])
    c["orders_after_call"] = [{"order": o["sales_order_id"], "source": o["source"], "at": o["created_on"], "total": o["grand_total"], "items": items.get(o["sales_order_id"], [])}
        for o in ords if o["farmer_id"] == c["farmer_id"] and o["created_on"] >= c["call_start"] and o["created_on"] <= c["call_start"] + datetime.timedelta(days=1)]
os.makedirs(OUT, exist_ok=True)
p = os.path.join(OUT, f"day_{d0}.json")
json.dump(calls, open(p, "w", encoding="utf-8"), ensure_ascii=False, default=str)
print(f"{len(calls)} calls, {sum(bool(c['transcript']) for c in calls)} with transcript, {sum(bool(c['orders_after_call']) for c in calls)} with an order within 24h -> {p}")
