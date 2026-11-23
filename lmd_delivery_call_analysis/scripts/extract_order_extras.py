"""
Order-level extras for the return-risk work: committed delivery date, COD, order value, product groups.
For every order in output/<dir>/packages.json (written by extract_partner_funnel.py).

  committed date = order_management_ordermetadata.order_delivery_date (epoch ms, midnight IST),
                   joined on ordermetadata.order_id = order_management_order.sales_order_id (99.6% of Oct orders).
  items          = order_management_orderitem -> pristine_wms_prod_db.item_mst -> sub_sub_product_group_mst
                   (same path as extract_lmd_data.py ORDER_ITEMS_QUERY).
Four simple queries merged in Python. One combined query with a regex id CTE hit BigQuery's CPU limit on
33k October orders (billingTierLimitExceeded after 65 min); the split queries take seconds.
Writes output/<dir>/order_extras.json (one row per order; items as a list).
Usage: /usr/bin/python3 scripts/extract_order_extras.py [--dir partner_funnel] [--dry]
"""
import collections as C
import json
import re
import sys
from google.cloud import bigquery

D = sys.argv[sys.argv.index("--dir") + 1] if "--dir" in sys.argv else "partner_funnel"
DRY = "--dry" in sys.argv
oids = sorted({p["order_id"] for p in json.load(open(f"output/{D}/packages.json"))})
so_of = {o: int(m.group(1)) for o in oids if (m := re.match(r"^[0-9]{4}([0-9]+)$", o))}
SO = sorted(set(so_of.values()))
cl = bigquery.Client(project="agrostar-data")


def run(q, params):
    cfg = bigquery.QueryJobConfig(query_parameters=params, dry_run=DRY, use_query_cache=False)
    j = cl.query(q, job_config=cfg)
    if DRY:
        print(f"  {round(j.total_bytes_processed / 1e9, 2)} GB  {q.split('FROM')[1].split()[0]}")
        return []
    return [dict(r) for r in j.result()]


S = [bigquery.ArrayQueryParameter("s", "INT64", SO)]
order = run("SELECT sales_order_id, created_on, cash_on_delivery cod, grand_total, online_paid_amount, advance_order_date "
            "FROM `agrostar-data.prod_db_views.order_management_order` WHERE sales_order_id IN UNNEST(@s)", S)
meta = run("SELECT order_id, ANY_VALUE(order_delivery_date) odd "
           "FROM `agrostar-data.prod_db_views.order_management_ordermetadata` WHERE order_id IN UNNEST(@s) GROUP BY 1", S)
items = run("SELECT order_id, item_sku sku, quantity qty, total_price price "
            "FROM `agrostar-data.prod_db_views.order_management_orderitem` WHERE order_id IN UNNEST(@s)", S)
skus = sorted({i["sku"] for i in items if i["sku"]}) or ["-"]
grp = run("SELECT im.item_code, COALESCE(NULLIF(g.sub_sub_product_group_name, ''), NULLIF(im.sub_sub_product_group, '')) grp "
          "FROM `agrostar-data.pristine_wms_prod_db.item_mst` im LEFT JOIN `agrostar-data.pristine_wms_prod_db.sub_sub_product_group_mst` g "
          "ON g.sub_sub_product_group_code = im.sub_sub_product_group WHERE im.item_code IN UNNEST(@k)",
          [bigquery.ArrayQueryParameter("k", "STRING", skus)])
if DRY:
    print(len(oids), "orders")
    sys.exit()
o_by = {r["sales_order_id"]: r for r in order}
m_by = {r["order_id"]: r["odd"] for r in meta}
g_by = {r["item_code"]: r["grp"] for r in grp}
it_by = C.defaultdict(list)
for i in items:
    i["grp"] = g_by.get(i["sku"])
    it_by[i["order_id"]].append(i)
rows = []
for oid in oids:
    s = so_of.get(oid)
    o = o_by.get(s, {})
    r = {"order_id": oid, "created_on": o.get("created_on"), "cod": o.get("cod"), "grand_total": o.get("grand_total"),
         "online_paid_amount": o.get("online_paid_amount"), "advance_order_date": o.get("advance_order_date"),
         "committed_ms": m_by.get(s), "items": it_by.get(s, [])}
    for k, v in r.items():
        if hasattr(v, "isoformat"):
            r[k] = v.isoformat()
    rows.append(r)
json.dump(rows, open(f"output/{D}/order_extras.json", "w"), default=str)
print(len(rows), "orders;", sum(1 for r in rows if r["committed_ms"]), "with committed date;",
      sum(1 for r in rows if r["items"]), "with items")
