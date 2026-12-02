"""Fetch delivery outcomes for the 1-3 Oct cohort orders (read-only). Writes output/outcomes.json {order_id: {packages:[{code,status,history:[[status,ts,reason]]}]}}.
  /usr/bin/python3 -W ignore scripts/fetch_outcomes.py --dry-run   |   (no flag) run"""
import json, glob, os, sys
from google.cloud import bigquery
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import OUT
ids = sorted({r["order_id"] for d in ("2026-10-01", "2026-10-02", "2026-10-03") for r in json.load(open(f"{OUT}/cohort_{d}_{d}.json"))})
Q = """
SELECT p.order_id, p.code AS package_id, p.delivery_status AS current_status, h.delivery_status AS hist_status, h.created_on, h.reason
FROM `agrostar-data.prod_db_views.delivery_shippingpackage` p
LEFT JOIN `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory` h ON h.package_id = p.code
WHERE p.order_id IN UNNEST(@ids)
ORDER BY p.code, h.created_on"""
bq = bigquery.Client(project="agrostar-data")
cfg = bigquery.QueryJobConfig(query_parameters=[bigquery.ArrayQueryParameter("ids", "STRING", ids)], dry_run="--dry-run" in sys.argv)
j = bq.query(Q, job_config=cfg)
if "--dry-run" in sys.argv: print(f"{len(ids)} orders; would scan {j.total_bytes_processed/1e9:.2f} GB"); sys.exit()
out = {}
for r in j.result():
    o = out.setdefault(r["order_id"], {}); pk = o.setdefault(r["package_id"], {"status": r["current_status"], "history": []})
    if r["hist_status"]: pk["history"].append([r["hist_status"], str(r["created_on"]), r["reason"]])
json.dump(out, open(f"{OUT}/outcomes.json", "w"), ensure_ascii=False)
print(len(out), "orders with packages;", sum(len(v) for v in out.values()), "packages")
