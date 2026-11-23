"""
LMD partner funnel, October 2026: what each LMD partner did on the orders they were given,
using three sources -- package status history (partner app actions), the Airtel call log
(every dial on the package) and the call audits (what the farmer said on connected calls).

Cohort = FC + DVS packages whose FIRST `in_transit` (dispatched to the partner) is in
1-31 Oct 2026 (IST wall-clock, as stored).
  DVS = order_type 'STORE-ORDER' (this includes some CI* packages -- user, 2026-11-17)
        or package code starting 'STORE_'.
  FC  = package code starting 'SI' that is not a store order.
  Everything else (UI* B2B, COCO CI*, RP/RR returns) is left out.
Partner = delivery_shippingpackage.to_franchise_id.

Audits have no call time and no shared id with the call log. Each audit is linked to the
call-log row on the same package whose total `duration` is within 2 s of the audit's
call duration and which ended between 3 days before and 10 min after the audit row
(nearest wins). 96% of October audits link this way (checked 2026-11-17).
Calls to Saathi-partner numbers are flagged (to_saathi) so the build can set them aside.
No phone numbers are exported.

Writes output/partner_funnel/{packages,history,call_log,audits,franchises}.json
Usage:
  /usr/bin/python3 scripts/extract_partner_funnel.py --dry-run
  /usr/bin/python3 scripts/extract_partner_funnel.py [name ...] [--from 2026-11-01 --to 2026-11-15 --out return_risk_nov]
"""
import datetime
import json
import os
import sys

from google.cloud import bigquery

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


# --from/--to = first-in_transit window (IST, TO exclusive); --out = folder under output/. Defaults = October run.
FROM, TO = _arg("--from", "2026-10-01"), _arg("--to", "2026-11-01")
OUT = os.path.join(BASE, "output", _arg("--out", "partner_funnel"))

COHORT = f"""
  WITH ft AS (
    SELECT package_id, MIN(created_on) dispatched_at
    FROM `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory`
    WHERE delivery_status = 'in_transit'
    GROUP BY 1
    HAVING MIN(created_on) >= '{FROM}' AND MIN(created_on) < '{TO}'),
  p AS (
    SELECT p.code package_id, p.order_id, p.to_franchise_id, p.delivery_status current_status,
           ft.dispatched_at, o.order_type, o.source, o.created_on order_created_on, o.shipping_address_id
    FROM `agrostar-data.prod_db_views.delivery_shippingpackage` p
    JOIN ft ON ft.package_id = p.code
    LEFT JOIN `agrostar-data.prod_db_views.order_management_order` o
      ON o.sales_order_id = SAFE_CAST(REGEXP_EXTRACT(p.order_id, r'^[0-9]{{4}}([0-9]+)') AS INT64))
  SELECT *, CASE WHEN order_type = 'STORE-ORDER' OR package_id LIKE 'STORE\\\\_%' THEN 'DVS'
                 WHEN package_id LIKE 'SI%' THEN 'FC' END pkg_type
  FROM p
  WHERE order_type = 'STORE-ORDER' OR package_id LIKE 'STORE\\\\_%' OR package_id LIKE 'SI%'
"""

SAATHI = """
  SELECT DISTINCT RIGHT(CAST(m AS STRING), 10) mob
  FROM `agrostar-data.replica_galaxy_views.institution` i
  JOIN `agrostar-data.replica_prod_db_views.csr_farmer` f
    ON CAST(f.farmer_id AS STRING) = CAST(i.reference_customer_id AS STRING),
  UNNEST([f.mobile_1, f.mobile_2, f.mobile_3]) m
  WHERE i.ancestor_institutions_name LIKE '%Sathi%' AND m IS NOT NULL
"""

DUR = """(SELECT 3600 * CAST(SPLIT(x, ':')[OFFSET(0)] AS INT64) + 60 * CAST(SPLIT(x, ':')[OFFSET(1)] AS INT64)
          + CAST(SPLIT(x, ':')[OFFSET(2)] AS INT64) FROM UNNEST([CAST(a.meta_data_call_duration AS STRING)]) x)"""

QUERIES = {
    "packages": f"""
WITH c AS ({COHORT})
SELECT c.package_id, c.order_id, c.to_franchise_id, c.current_status, c.dispatched_at, c.order_type,
       c.source, c.order_created_on, c.pkg_type, s.state, s.district
FROM c LEFT JOIN `agrostar-data.prod_db_views.csr_shippingaddress` s ON s.id = c.shipping_address_id
""",
    "history": f"""
WITH c AS (SELECT package_id FROM UNNEST(@pkgs) package_id),
rs AS (SELECT string_id_id, ANY_VALUE(string) txt
       FROM `agrostar-data.prod_agroex_db_views.delivery_localisedstring`
       WHERE LOWER(language) LIKE 'en%' GROUP BY 1)
SELECT h.package_id, h.delivery_status, h.created_on, h.platform, h.channel,
       COALESCE(rs.txt, IF(REGEXP_CONTAINS(IFNULL(h.reason, ''), r'^[0-9a-f-]{{20,}}$'), NULL, h.reason)) reason
FROM `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory` h
JOIN c ON c.package_id = h.package_id
LEFT JOIN rs ON rs.string_id_id = h.reason
""",
    "call_log": f"""
WITH c AS (SELECT package_id FROM UNNEST(@pkgs) package_id)
SELECT l.obj_id, l.packageId package_id, l.startTime, l.endTime, l.duration, l.conversationDuration,
       l.Destination_Status_Detail dest_status, l.Caller_Status_Detail caller_status,
       l.Destination_Number IS NULL no_dest
FROM `agrostar-data.prod_agroex_db_views.intelliphone_calls_insights` l
JOIN c ON c.package_id = l.packageId
WHERE l.createdOn >= TIMESTAMP_SUB(TIMESTAMP '{FROM}', INTERVAL 6 DAY)
""",
    "audits": f"""
WITH c AS (SELECT package_id FROM UNNEST(@pkgs) package_id),
s AS ({SAATHI}),
a AS (
  SELECT a.call_id, a.package_id, a.created_at, {DUR} dur_s,
         RIGHT(REGEXP_REPLACE(CAST(a.destination_number AS STRING), r'[^0-9]', ''), 10) d,
         UPPER(a.call_outcome) call_outcome, a.farmer_willing_to_accept_delivery willing,
         a.farmer_denied_cancellation_otp denied_otp, a.action_type, a.action_initiated_by,
         a.reason_category_known reason, a.delivery_date, a.alternate_delivery_date,
         a.audit_a1_greeting_done a1, a.audit_a2_farmer_identity_confirmed a2,
         a.audit_a3_order_confirmation_done a3, a.audit_a4_delivery_availability_checked a4,
         a.audit_a5_delivery_time_confirmed a5, a.audit_a6_delivery_location_confirmed a6,
         a.audit_a7_farmer_queries_resolved a7, a.audit_a8_professional_and_polite_communication a8,
         a.audit_a9_delivery_commitment_obtained a9, a.audit_a10_proper_call_closing a10,
         a.ai_conflict_detected conflict, a.ai_conflict_summary conflict_summary,
         UPPER(a.overall_call_sentiment) sentiment, a.ai_delivery_summary summary, a.meta_data_recording_url rec_url
  FROM `agrostar-data.prod_agroex_db_views.lmd_call_audits` a
  JOIN c ON c.package_id = a.package_id
  WHERE a.processing_status = 'success'),
l AS (
  SELECT l.obj_id, l.packageId, l.duration / 1000 dd, l.startTime, l.endTime
  FROM `agrostar-data.prod_agroex_db_views.intelliphone_calls_insights` l
  JOIN c ON c.package_id = l.packageId
  WHERE l.createdOn >= TIMESTAMP_SUB(TIMESTAMP '{FROM}', INTERVAL 6 DAY) AND l.conversationDuration > 0),
m AS (
  SELECT a.call_id, l.obj_id, l.startTime, l.endTime
  FROM a JOIN l ON l.packageId = a.package_id AND ABS(l.dd - a.dur_s) <= 2
   AND l.endTime BETWEEN TIMESTAMP_SUB(a.created_at, INTERVAL 3 DAY) AND TIMESTAMP_ADD(a.created_at, INTERVAL 10 MINUTE)
  QUALIFY ROW_NUMBER() OVER (PARTITION BY a.call_id ORDER BY TIMESTAMP_DIFF(a.created_at, l.endTime, SECOND)) = 1)
SELECT a.* EXCEPT (d), s.mob IS NOT NULL to_saathi, m.obj_id log_obj_id, m.startTime call_start, m.endTime call_end
FROM a LEFT JOIN s ON s.mob = a.d LEFT JOIN m USING (call_id)
""",
    "franchises": f"""
WITH ids AS (SELECT to_franchise_id FROM UNNEST(@fids) to_franchise_id)
SELECT f.id franchise_id, f.is_active, f.group_id, u.username,
       TRIM(CONCAT(IFNULL(u.first_name, ''), ' ', IFNULL(u.last_name, ''))) name
FROM `agrostar-data.prod_db_views.delivery_franchise` f
JOIN ids ON ids.to_franchise_id = f.id
LEFT JOIN `agrostar-data.prod_db_views.delivery_userinformation` u ON u.username = f.user_info_id
""",
}


def _default(o):
    if isinstance(o, datetime.datetime):
        return o.isoformat(timespec="seconds")
    if hasattr(o, "isoformat"):
        return o.isoformat()
    return str(o)


def main():
    dry = "--dry-run" in sys.argv
    vals = {sys.argv[i + 1] for i, a in enumerate(sys.argv[:-1]) if a in ("--from", "--to", "--out")}
    only = [a for a in sys.argv[1:] if not a.startswith("--") and a not in vals]
    bq = bigquery.Client(project="agrostar-data")
    os.makedirs(OUT, exist_ok=True)
    pk_path = os.path.join(OUT, "packages.json")
    pkgs, fids = [], []
    if os.path.exists(pk_path):
        P = json.load(open(pk_path, encoding="utf-8"))
        pkgs = sorted({r["package_id"] for r in P})
        fids = sorted({r["to_franchise_id"] for r in P if r["to_franchise_id"] is not None})
    for name, q in QUERIES.items():
        if only and name not in only:
            continue
        # Later queries take the package list from packages.json instead of re-running the cohort scan.
        params = [bigquery.ArrayQueryParameter("pkgs", "STRING", pkgs),
                  bigquery.ArrayQueryParameter("fids", "INT64", fids)] if name != "packages" else []
        if name != "packages" and not pkgs:
            print(f"{name}: run 'packages' first"); continue
        if dry:
            job = bq.query(q, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False, query_parameters=params))
            print(f"{name}: {job.total_bytes_processed / 1e9:,.2f} GB")
            continue
        rows = [dict(r.items()) for r in bq.query(q, job_config=bigquery.QueryJobConfig(query_parameters=params)).result()]
        with open(os.path.join(OUT, f"{name}.json"), "w", encoding="utf-8") as f:
            json.dump(rows, f, default=_default, ensure_ascii=False, separators=(",", ":"))
        print(f"{name}: {len(rows):,} rows")
        if name == "packages":
            pkgs = sorted({r["package_id"] for r in rows})
            fids = sorted({r["to_franchise_id"] for r in rows if r["to_franchise_id"] is not None})
    if not dry and not only:
        with open(os.path.join(OUT, "extract_meta.json"), "w") as f:
            json.dump({"extracted_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}, f)


if __name__ == "__main__":
    main()
