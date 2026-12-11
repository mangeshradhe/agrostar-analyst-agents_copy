"""Export one row per bad (REJECT-bin) barcode with location, item, last event, process and reason.

    python3 bad_inventory/export_barcodes.py   ->  ~/Downloads/bad_inventory_barcodes_<date>.csv
"""
import csv, pathlib, datetime
from google.cloud import bigquery

HERE = pathlib.Path(__file__).parent
out = pathlib.Path.home() / "Downloads" / f"bad_inventory_barcodes_{datetime.date.today():%Y-%m-%d}.csv"
client = bigquery.Client(project="agrostar-data")
rows = client.query((HERE / "barcode_detail.sql").read_text()).result()
cols = [f.name for f in rows.schema]
n = dup = 0
seen = set()
with open(out, "w", newline="", encoding="utf-8-sig") as f:   # utf-8-sig so Excel shows ₹ / Hindi text correctly
    w = csv.writer(f)
    w.writerow(cols)
    for r in rows:
        vals = ["" if r[c] is None else (int(r[c]) if isinstance(r[c], float) and r[c].is_integer() else r[c]) for c in cols]
        key = tuple(str(v) for v in vals)
        if key in seen:      # WMS sometimes holds the same serial twice in the same bin
            dup += 1
            continue
        seen.add(key)
        w.writerow(vals)
        n += 1
print(f"Wrote {n:,} rows to {out} (dropped {dup} exact duplicate rows)")
