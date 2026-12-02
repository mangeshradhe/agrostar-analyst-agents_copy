"""Is there written proof behind the 'pricing concern' call tag? Compares the AI call-audit table (call_audit_data) with the call tag.
call_audit_data only covers a few days (25-29 June 2026), so this is a pilot check. Writes output/audit_check.json."""
import json, re, os
from google.cloud import bigquery
bq = bigquery.Client(project="agrostar-data")
Q = """SELECT a.meta_data_call_id id, MIN(a.meta_data_call_start_time) st, ANY_VALUE(a.raw_analysis_entities_pricing_concern) pc, ANY_VALUE(a.raw_analysis_ai_insights_call_summary) summ,
 (SELECT ANY_VALUE(custom_entities_Pricing_Concern) FROM `agrostar-data.genesys_db_views.disposition_data` d WHERE d.meta_data_call_id=a.meta_data_call_id AND d.meta_data_call_start_time>=TIMESTAMP '2026-06-24' AND d.meta_data_call_start_time<TIMESTAMP '2026-06-30') dpc
FROM `agrostar-data.genesys_db_views.call_audit_data` a GROUP BY a.meta_data_call_id"""
rows = [dict(r) for r in bq.query(Q).result()]
pw = re.compile(r"pric|cost|expens|cheap|rate|discount|afford|money|rupee", re.I)
y = lambda v: (v or "").strip().lower().startswith("y")
ai_yes = [r for r in rows if y(r["pc"])]
both = [r for r in rows if (r["dpc"] or "").strip()]
out = {"n": len(rows), "first": str(min(r["st"] for r in rows))[:10], "last": str(max(r["st"] for r in rows))[:10], "ai_yes": len(ai_yes),
       "ai_yes_summary_mentions_price": sum(bool(pw.search(r["summ"] or "")) for r in ai_yes),
       "tag_present": len(both), "service_or_sales_calls": None, "tag_agrees_with_ai": sum(1 for r in both if y(r["dpc"]) == y(r["pc"]))}
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "output", "audit_check.json"), "w"))
print(out)
