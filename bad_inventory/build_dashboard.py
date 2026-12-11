"""Build the Bad Inventory dashboard as one self-contained HTML file.

Runs three BigQuery queries (by_facility.sql ~0.2 GB, by_last_document.sql ~42 GB,
by_reason.sql ~41 GB),
embeds the rows in the page, and writes bad_inventory_dashboard.html next to this script.
The HTML needs no connection: open it in any browser. Re-run this script to refresh.

    python3 bad_inventory/build_dashboard.py
"""
import json
import pathlib
from datetime import datetime, timezone, timedelta

from google.cloud import bigquery

HERE = pathlib.Path(__file__).parent
OUT = HERE / "bad_inventory_dashboard.html"
PROJECT = "agrostar-data"


def run(sql_file):
    client = bigquery.Client(project=PROJECT)
    sql = (HERE / sql_file).read_text()
    rows = client.query(sql).result()
    out = []
    for r in rows:
        d = dict(r.items())
        for k, v in d.items():
            if isinstance(v, float) and v.is_integer():
                d[k] = int(v)
        out.append(d)
    return out


def main():
    print("Running by_facility.sql ...")
    fac = run("by_facility.sql")
    print(f"  {len(fac)} facilities")
    print("Running by_last_document.sql (scans the stock ledger, ~1-2 min) ...")
    docs = run("by_last_document.sql")
    print(f"  {len(docs)} document rows")
    print("Running by_reason.sql (walks each barcode's ledger history, ~1-2 min) ...")
    reasons = run("by_reason.sql")
    print(f"  {len(reasons)} reason rows")
    ist = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    data = {
        "as_of": ist.strftime("%d %b %Y, %I:%M %p IST"),
        "facilities": fac,
        "documents": docs,
        "reasons": reasons,
    }
    html = (HERE / "dashboard_template.html").read_text()
    html = html.replace("/*__DATA__*/null", json.dumps(data, separators=(",", ":"), default=str))
    OUT.write_text(html)
    print(f"Wrote {OUT} ({OUT.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()
