# Saathi partner eNACH + cheque status

One row per Saathi partner: eNACH status, physical cheque status, number of cheques.

| File | What it is |
|---|---|
| `build_csv.py` | Rebuilds the CSV from the two Google Sheets (exported as xlsx with rclone) and `galaxy_views.institution`. Rules and usage are in its docstring. |

Output is written wherever you point it; the delivered copy is `~/Downloads/saathi_partner_enach_cheque_status.csv`.

Open: "Yes" and "Merger Bank" in the cheque sheet are counted as 3 cheques. This is an assumption, not confirmed.
