"""Saathi partner eNACH + physical cheque status CSV.

Usage:
  rclone backend copyid gdrive: 1KPqzKL8SRWN7mB7Hfx3DYz843Tfdh3dLw3zvXuW0VdM <dir>/ --drive-export-formats xlsx
  rclone backend copyid gdrive: 1HOAyQThHKvNEYvueGs45SppMQi-phm8bC2xPjHW7Mns <dir>/ --drive-export-formats xlsx
  python3 build_csv.py "<dir>/Bank Validation MIS reports.xlsx" "<dir>/Consol Cheque status.xlsx" out.csv

Rules (agreed with Darpan, 2026-12-15):
  Partners  galaxy_views.institution, ancestor name starts with "agrostar sathi" (any case), status ACTIVE/INACTIVE, archive = false.
  eNACH     'Mandate Report' tab. A deactivation is a NEW row with the same UMRN (the Final Approved row stays), so a mandate is
            live only if its UMRN has a Final Approved row and no Deactivated row. Partner = Yes if any mandate is live.
  Cheques   'Original' tab, column THIS COLUMN IS FOR PANILTEAM gives both status and count (see MAP).
            "Yes" and "Merger Bank" = 3 cheques is an assumption, not yet confirmed.
  Partner not in the cheque sheet = No, 0.
"""
import csv, sys, warnings
from collections import defaultdict
warnings.filterwarnings("ignore")
import openpyxl
from google.cloud import bigquery

MAP = {"Yes": ("Yes", 3), "Only has 2 cheques": ("Yes", 2), "Merger Bank": ("Yes", 3),
       "Merger Bank and Only has 2 cheques": ("Yes", 2), "No": ("No", 0)}


def norm(v):
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return None if v is None else str(v).strip()


def rows(path, sheet):
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)[sheet]
    return [list(r) for r in ws.iter_rows(values_only=True)]


def main(mandate_xlsx, cheque_xlsx, out_csv):
    q = """SELECT DISTINCT CAST(reference_customer_id AS STRING) pid
           FROM `agrostar-data.galaxy_views.institution`
           WHERE LOWER(ancestor_institutions_name) LIKE 'agrostar sathi%'
             AND status IN ('ACTIVE','INACTIVE') AND archive = FALSE AND reference_customer_id IS NOT NULL"""
    partners = sorted((r.pid for r in bigquery.Client(project="agrostar-data").query(q).result()), key=int)

    m = rows(mandate_xlsx, "Mandate Report")
    ix = {n: i for i, n in enumerate(m[0]) if n}
    umrn = defaultdict(list)
    for r in m[1:]:
        st = r[ix["Status"]]
        if st is None:
            continue
        assert st in ("Final Approved", "Deactivated"), st
        umrn[str(r[ix["UMRN"]]).strip()].append((norm(r[ix["Unique Reference Number"]]), st))
    enach = {v[0][0] for v in umrn.values()
             if "Final Approved" in {s for _, s in v} and "Deactivated" not in {s for _, s in v}}

    c = rows(cheque_xlsx, "Original")
    cx = {str(n).strip(): i for i, n in enumerate(c[3]) if n}   # header is on row 4
    chq = {}
    for r in c[4:]:
        if r[cx["PARTNER ID"]] in (None, ""):
            continue
        p = norm(r[cx["PARTNER ID"]])
        assert p not in chq, p
        chq[p] = MAP[str(r[cx["THIS COLUMN IS FOR PANILTEAM"]]).strip()]

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["partner_id", "enach_status", "physical_cheque_status", "no_of_cheques"])
        for p in partners:
            s, n = chq.get(p, ("No", 0))
            w.writerow([p, "Yes" if p in enach else "No", s, n])
    print(len(partners), "partners ->", out_csv)


if __name__ == "__main__":
    main(*sys.argv[1:4])
