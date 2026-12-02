"""Fetch transcripts + orders for slice [lo:hi) of each day's Sobol sample, written as shards of 50 calls.
  /usr/bin/python3 -W ignore scripts/fetch_plan.py --lo 0 --hi 300 [--skip 2026-10-14] [--dry-run]
Shard file: output/sd/<date>_<k>.json   (list of calls, local idx 0..49)"""
import argparse, json, os, datetime
from google.cloud import bigquery
ap = argparse.ArgumentParser(); ap.add_argument("--lo", type=int, default=0); ap.add_argument("--hi", type=int, default=300)
ap.add_argument("--skip", nargs="*", default=[]); ap.add_argument("--only", nargs="*", default=[]); ap.add_argument("--shard", type=int, default=50); ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()
H = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(H, "..", "output", "sd"); os.makedirs(OUT, exist_ok=True)
plan = json.load(open(os.path.join(H, "..", "output", "sample_plan.json")))
meta = {}
for l in open(os.path.join(H, "..", "output", "month_calls.jsonl")):
    r = json.loads(l); meta[r["call_id"]] = r
bq = bigquery.Client(project="agrostar-data")
P = lambda n, t, v: bigquery.QueryJobConfig(query_parameters=[bigquery.ArrayQueryParameter(n, t, v)])
tot = 0
for day, ids in sorted(plan.items()):
    if day in a.skip or (a.only and day not in a.only): continue
    ids = ids[a.lo:a.hi]; d0 = day; d1 = (datetime.date.fromisoformat(d0) + datetime.timedelta(days=1)).isoformat()
    # since 2026-11-02 the transcript table is one row per call, turns nested in `transcription`; filter call_start_time_utc to prune
    TR = f"""SELECT t.call_id, x.speaker_type, SAFE_CAST(x.start_time AS FLOAT64) AS t, x.transcript FROM `agrostar-data.prod_db_views.call_transcription_data` t, UNNEST(t.transcription) x
      WHERE t.call_start_time_utc >= TIMESTAMP_SUB(TIMESTAMP '{d0}', INTERVAL 1 DAY) AND t.call_start_time_utc < TIMESTAMP_ADD(TIMESTAMP '{d1}', INTERVAL 1 DAY)
        AND t.call_id IN UNNEST(@ids) ORDER BY call_id, t"""
    OR = f"""SELECT m.owner_id AS farmer_id, m.sales_order_id, m.created_on, m.source, m.grand_total FROM `agrostar-data.prod_db_views.order_management_order` m
      WHERE m.created_on >= TIMESTAMP '{d0}' AND m.created_on < TIMESTAMP_ADD(TIMESTAMP '{d1}', INTERVAL 1 DAY) AND m.owner_id IN UNNEST(@f)"""
    if a.dry_run:
        gb = bq.query(TR.replace("@ids", "['x']"), job_config=bigquery.QueryJobConfig(dry_run=True)).total_bytes_processed / 1e9
        print(day, len(ids), "%.2f GB transcripts" % gb); tot += 1
        if tot == 2: break
        continue
    utt = {}
    for r in bq.query(TR, job_config=P("ids", "STRING", ids)).result(): utt.setdefault(r["call_id"], []).append([r["speaker_type"], r["transcript"], round(r["t"] or 0, 1)])
    fids = list({meta[i]["farmer_id"] for i in ids})
    ords = [dict(r.items()) for r in bq.query(OR, job_config=P("f", "INT64", fids)).result()]
    items = {}
    sids = [o["sales_order_id"] for o in ords]
    if sids:
        for r in bq.query("SELECT order_id AS sid, item_name FROM `agrostar-data.prod_db_views.order_management_orderitem` WHERE order_id IN UNNEST(@s)", job_config=P("s", "INT64", sids)).result(): items.setdefault(r["sid"], []).append(r["item_name"])
    byf = {}
    for o in ords: byf.setdefault(o["farmer_id"], []).append(o)
    calls = []
    for k, i in enumerate(ids):
        m = meta[i]; st = datetime.datetime.fromisoformat(m["call_start"]).replace(tzinfo=None)
        c = {"call_id": i, "sample_pos": a.lo + k, "call_start": m["call_start"], "duration_sec": m["duration_sec"], "direction": m["direction"], "agent_id": m["agent_id"], "farmer_id": m["farmer_id"], "transcript": utt.get(i, []),
             "orders_after_call": [{"order": o["sales_order_id"], "source": o["source"], "at": str(o["created_on"]), "items": items.get(o["sales_order_id"], [])}
                                   for o in byf.get(m["farmer_id"], []) if st <= o["created_on"].replace(tzinfo=None) <= st + datetime.timedelta(days=1)]}
        calls.append(c)
    for k in range(0, len(calls), a.shard):
        json.dump(calls[k:k + a.shard], open(os.path.join(OUT, f"{day}_{(a.lo + k) // a.shard:02d}.json"), "w", encoding="utf-8"), ensure_ascii=False, default=str)
    print(day, len(calls), "calls,", sum(bool(c["transcript"]) for c in calls), "with transcript")
