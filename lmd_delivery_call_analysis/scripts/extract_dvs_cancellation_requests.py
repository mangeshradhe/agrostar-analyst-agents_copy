"""
DVS cancellation requests (LMD partner raises in app -> farmer OTP or call-centre CRM ticket -> accepted/rejected)
for every October DVS package in output/partner_funnel/packages.json.
Tables: prod_db_views.delivery_cancellationrequest (+ history). Scans ~3 MB.
Writes output/partner_funnel/cancellation_requests.json
Usage: /usr/bin/python3 scripts/extract_dvs_cancellation_requests.py [--dry] [--dir partner_funnel]
"""
import json, sys
from google.cloud import bigquery
D = sys.argv[sys.argv.index("--dir") + 1] if "--dir" in sys.argv else "partner_funnel"   # folder under output/
pk = json.load(open(f"output/{D}/packages.json"))
pkgs = sorted({p["package_id"] for p in pk if p["pkg_type"] == "DVS"})
Q = """
WITH c AS (SELECT package_id FROM UNNEST(@pkgs) package_id)
SELECT r.id req_id, r.package_id, r.request_status, r.crm_ticket_uuid IS NOT NULL has_ticket, r.otp IS NOT NULL has_otp,
       r.created_on req_created, r.updated_on req_updated,
       h.request_status h_status, h.reason, h.comment, h.platform, h.created_by, h.created_on h_created
FROM `agrostar-data.prod_db_views.delivery_cancellationrequest` r
JOIN c USING (package_id)
LEFT JOIN `agrostar-data.prod_db_views.delivery_cancellationrequesthistory` h ON h.cancellation_request_id = r.id
"""
cl = bigquery.Client(project="agrostar-data")
cfg = bigquery.QueryJobConfig(query_parameters=[bigquery.ArrayQueryParameter("pkgs", "STRING", pkgs)],
                              dry_run="--dry" in sys.argv, use_query_cache=False)
job = cl.query(Q, job_config=cfg)
if "--dry" in sys.argv:
    print(len(pkgs), "packages;", round(job.total_bytes_processed / 1e6, 1), "MB would be scanned"); sys.exit()
rows = [dict(r) for r in job.result()]
for r in rows:
    for k, v in r.items():
        if hasattr(v, "isoformat"): r[k] = v.isoformat()
json.dump(rows, open(f"output/{D}/cancellation_requests.json", "w"), indent=0)
print(len(rows), "rows")
