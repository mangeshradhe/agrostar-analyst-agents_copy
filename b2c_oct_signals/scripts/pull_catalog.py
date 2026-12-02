"""Pull a slim item catalog (names + product_group / sub_product_group / sub_sub_product_group). ~4 MB scan.
  /usr/bin/python3 -W ignore scripts/pull_catalog.py"""
import json, os
from google.cloud import bigquery
bq = bigquery.Client(project="agrostar-data")
Q = """SELECT item_code, name, product_group, sub_product_group, sub_sub_product_group, item_label, brand_code
FROM `agrostar-data.pristine_wms_prod_db.item_mst`"""
j = bq.query(Q, job_config=bigquery.QueryJobConfig(dry_run=True)); print(f"scan {j.total_bytes_processed/1e6:.1f} MB")
rows = [dict(r.items()) for r in bq.query(Q).result()]
json.dump(rows, open(os.path.join(os.path.dirname(__file__), "..", "output", "item_catalog_slim.json"), "w"), ensure_ascii=False)
print(len(rows), "items")
