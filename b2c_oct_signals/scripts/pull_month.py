"""Pull EVERY farmer call >44 s for a date range with its disposition fields (cheap, structured), for the all-calls layer and for sampling.
  /usr/bin/python3 -W ignore scripts/pull_month.py --start 2026-10-01 --end 2026-10-17 [--dry-run]    (end is exclusive)
Writes output/month_calls.jsonl  (customer-linked, gitignored)."""
import argparse, json, os
from google.cloud import bigquery
ap = argparse.ArgumentParser(); ap.add_argument("--start", required=True); ap.add_argument("--end", required=True); ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()
Q = f"""
WITH c AS (
  SELECT meta_data_call_id AS call_id, ANY_VALUE(meta_data_call_start_time) AS call_start,
    ANY_VALUE(SAFE_CAST(meta_data_call_duration AS FLOAT64)) AS duration_sec, ANY_VALUE(meta_data_call_direction) AS direction,
    ANY_VALUE(meta_data_agent_id) AS agent_id, ANY_VALUE(RIGHT(meta_data_client_id, 10)) AS mob,
    ANY_VALUE(custom_entities_Crop_Discussed) AS d_crop, ANY_VALUE(custom_entities_Crop_issue) AS d_issue, ANY_VALUE(custom_entities_Product_discussed) AS d_product,
    ANY_VALUE(custom_entities_Offer_Pitched) AS d_offer, ANY_VALUE(custom_entities_Pricing_Concern) AS d_price, ANY_VALUE(custom_entities_Land_holding) AS d_land,
    ANY_VALUE(disposition_levels_level_1) AS d_l1, ANY_VALUE(disposition_levels_level_2) AS d_l2, ANY_VALUE(disposition_levels_level_3) AS d_l3,
    ANY_VALUE(lead_interest) AS d_lead
  FROM `agrostar-data.genesys_db_views.disposition_data`
  WHERE meta_data_call_start_time >= TIMESTAMP '{a.start}' AND meta_data_call_start_time < TIMESTAMP '{a.end}'
  GROUP BY 1 HAVING duration_sec >= 45
), f AS (
  SELECT farmer_id, RIGHT(CAST(mob AS STRING), 10) AS mob
  FROM `agrostar-data.replica_prod_db_views.csr_farmer`, UNNEST([mobile_1, mobile_2, mobile_3]) mob WHERE mob IS NOT NULL
)
SELECT c.*, ANY_VALUE(f.farmer_id) AS farmer_id FROM c JOIN f ON f.mob = c.mob
GROUP BY call_id, call_start, duration_sec, direction, agent_id, mob, d_crop, d_issue, d_product, d_offer, d_price, d_land, d_l1, d_l2, d_l3, d_lead"""
bq = bigquery.Client(project="agrostar-data")
if a.dry_run:
    print(f"{bq.query(Q, job_config=bigquery.QueryJobConfig(dry_run=True)).total_bytes_processed/1e9:.2f} GB"); raise SystemExit
n = 0
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "output", "month_calls.jsonl"), "w") as f:
    for r in bq.query(Q).result():
        d = dict(r.items()); d["call_start"] = str(d["call_start"]); f.write(json.dumps(d, ensure_ascii=False, default=str) + "\n"); n += 1
print(n, "calls")
