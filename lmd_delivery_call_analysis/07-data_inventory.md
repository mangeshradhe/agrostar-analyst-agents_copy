# 07 — Data inventory: what is stored where, and the caveats

Written 2026-11-23. This file tells a new reader three things:

1. Which BigQuery tables the LMD call work reads, and the traps in each.
2. Which local files the scripts make, what is in them, and why they are **not** in git.
3. A summary of the hand-read "save an order" verdicts, without order IDs.

Nothing in `output/` or any rendered dashboard is committed. All of it holds farmer names, call
transcripts, recording paths or order-level data. Anyone with BigQuery read access can rebuild it with
the scripts (section 4).

---

## 1. BigQuery source tables (project `agrostar-data`)

| Table | What it holds | Used by | Caveats |
|---|---|---|---|
| `prod_agroex_db_views.lmd_call_audits` | One row per LMD partner↔farmer call, LLM-extracted: outcome, reason, sentiment, 10-point audit `audit_a1..a10`, conflict flag, summary | `extract_lmd_data.py`, `extract_cancel_requests.py`, `extract_partner_funnel.py`, `sql/order_rollup.sql` | Filter `processing_status='success'`. Model output, not ground truth. Sentiment and `delivery_state` have mixed casing (use `UPPER()`). YES/NO/NOT_OBSERVED strings, not booleans; NOT_OBSERVED = not discussed. Its own geography fields are ~95% empty. `to_saathi` is a JSON boolean. `created_at` is IST wall-clock stored as UTC. |
| `llm_transcripts.lmd_transcription_data` | Full transcripts of LMD calls | `extract_cancel_requests.py`, partner funnel / save-an-order re-reads | ~95–98% coverage. Use this one, **not** the `prod_agroex_db_views` copy (23 of 5,035). |
| `prod_agroex_db_views.intelliphone_calls_insights` | LMD call log, including unanswered calls | `extract_cancel_requests.py`, `extract_partner_funnel.py` | Lands in batches, ~2 weeks behind: check `MAX(createdOn)` first. Phone numbers are masked. No shared id with audits: link by package + total `duration` within 2 s of `meta_data_call_duration` (96% link). |
| `prod_agroex_db_views.delivery_localisedstring` | Text for status-history reason UUIDs | `extract_partner_funnel.py` | Join `string_id_id`. Resolves cancel reasons only; other UUIDs stay opaque. |
| `prod_db_views.delivery_shippingpackage` | Package → `order_id`, current status | most extract scripts, both SQL files | Cached metadata says 0 rows; it is live (7.5M+). Join `code = lmd_call_audits.package_id`. FC packages start `SI`, DVS packages start `STORE_`. |
| `prod_db_views.delivery_shippingpackagestatushistory` | Every package status change (the "digital events") | extract scripts, `sql/hold_baseline.sql` | Pull **all** packages of an order. `reason` is sometimes text, sometimes a UUID. Partner actions = `platform='APP'`. FC partners use `return_requested`; DVS use `cancellation_requested`. Same IST-as-UTC clock. |
| `prod_db_views.delivery_cancellationrequest` (+`history`) | DVS post-dispatch cancellation requests | `extract_dvs_cancellation_requests.py` | Read decisions from the **history** rows; `request_status` can be stale. |
| `prod_db_views.order_management_order` / `orderitem` / `ordermetadata` | Order header, lines, committed delivery date | `extract_lmd_data.py`, `extract_order_extras.py` | `order_id` = 4-digit YYMM prefix + `sales_order_id`; split orders end `_1`/`_2`. Use `REGEXP_EXTRACT(order_id, r'^[0-9]{4}([0-9]+)')`. `order_delivery_date` = epoch ms at IST midnight. |
| `prod_db_views.csr_shippingaddress` | Order shipping address (state/district/village) | `extract_lmd_data.py`, `extract_partner_funnel.py` | Use for geography (99.8% resolve). Raw SDTVP, not village-master-deduped. |
| `pristine_wms_prod_db.item_mst` + `sub_sub_product_group_mst` | SKU → product group | `extract_lmd_data.py items`, `extract_order_extras.py` | Not `prod_db_views.item_master` (no product group). `MKT` is mostly the welcome-kit add-on, so leave it out of product rankings. |
| `prod_db_views.delivery_franchise`, `delivery_userinformation`, `replica_galaxy_views.institution` | LMD partner names, logins, institution | `extract_partner_funnel.py` | Dashboards say "LMD partner", never bare "partner". |
| `replica_prod_db_views.csr_farmer` | Farmer → `mobile_1/2/3` | `extract_lmd_data.py` (sales-call match) | Always search all three numbers, not just the one in hand. |
| `genesys_db_views.disposition_data` + `prod_db_views.call_transcription_data` | The sales call that created each order, and its transcript | `extract_lmd_data.py sales`, `extract_sales_disposition.py` | Match on call **end** vs order `created_on` (±30 min = matched, 30 min–6 h before = probable). 71% of orders match. Scans are large (~18 GB and ~11 GB). |

**Recordings.** LMD audio is at `airtel-telephony.s3.amazonaws.com`, which serves with no auth (flagged
to security, not fixed). Sales-call audio is on an R2 bucket or office-network servers. This is why
dashboards with audio are opened locally and never published as Claude Artifacts.

---

## 2. Local files (`output/` and rendered dashboards) — not in git

Sizes are from 2026-11-23. "As of" = the extraction time in that folder's `extract_meta.json`.

| Path | Size | Made by | Holds | As of |
|---|---|---|---|---|
| `output/lmd_calls_data.json` | 135 MB | `extract_lmd_data.py` | All successful audits with summaries | 2026-10-14 |
| `output/lmd_order_packages.json`, `lmd_package_status_history.json` | 4 + 35 MB | same | Packages and status history for those orders | 2026-10-14 |
| `output/lmd_order_geo.json`, `lmd_order_items.json` | 3 + 10 MB | same (`items`) | Shipping geography, SKU lines + product group | 2026-10-14 |
| `output/lmd_sales_calls.json`, `lmd_order_sources.json`, `lmd_sales_disposition.json` | 155 + 2 + 9 MB | same (`sales`), `extract_sales_disposition.py` | Matched sales call + transcript per order (farmer PII) | 2026-10-14 |
| `output/hold_baseline_packages.json`, `hold_baseline_partners.json` | 63 + 21 MB | `sql/hold_baseline.sql` | FC vs DVS hold/return timing baselines | Oct 2026 |
| `output/sobol_sample_600.json`, `sobol_reads.jsonl` | small | `draw_sobol_sample.py`, `sobol_save.py` | The 600-call sample and Claude's read of each | Oct 2026 |
| `output/lmd_goals_data.json`, `lmd_targets_data.json`, `lmd_sales_reads_data.json` | < 1 MB | `build_*` scripts | Data behind the Goals tab | Oct 2026 |
| `output/sales_reads.jsonl`, `sales_batches/` | < 1 MB | `sales_reads_*` scripts | Mustard sales-call reads (paused) | Oct 2026 |
| `output/cancel_requests/` | ~20 MB | `extract_cancel_requests.py`, `analyze_cancel_requests.py` | Oct 1–25 cancel requests, call log, audits, transcripts, `reasons.json` (UUID → text) | 2026-10-27 |
| `output/partner_funnel/` | ~210 MB | `extract_partner_funnel.py`, `build_partner_funnel.py` | Oct 2026 FC+DVS orders, history, call log, audits, partner groups | 2026-11-17 |
| `output/saved_orders/`, `later_orders/`, `dvs_archived/` | ~5 MB | `build_saved_order_timelines.py`, `triage_later_orders.py`, `build_dvs_archived_timelines.py` + hand reads | Per-order timelines and the **hand verdicts** (`verdicts.txt`, `levers.txt`) | 2026-11-19/20 |
| `output/return_risk_nov/`, `return_risk/` | ~130 MB | `extract_order_extras.py`, `build_return_risk_snapshots.py`, `analyze_return_risk.py` | Daily order snapshots, model files, reports | 2026-11-20 |
| `output/session_20261120/` | ~20 MB | ad hoc | Working files and verdict backups from one session | 2026-11-20 |
| `dashboard/lmd_call_dashboard.html` + `lmd_sales_transcripts.js` | 152 + 61 MB | `render_dashboard.py` | Main order-journey dashboard + sales transcripts | 2026-10-14 |
| `dashboard/lmd_partner_funnel.html` | — | `render_partner_funnel.py` | Partner funnel dashboard | 2026-11-17 |
| `dashboard/save_an_order.html` | — | `build_save_order_dashboard.py` | "How to save an order", with recordings | 2026-11-20 |

The **hand verdicts** cannot be rebuilt from BigQuery: they are a person/Claude reading every call on
each order. Keep a backup outside the laptop (for example a restricted Drive folder). They are keyed by
an index into `triage.json` / `timelines.json`, so keep each folder together.

---

## 3. Save-an-order hand verdicts — summary (no order IDs)

**What was read.** Returned or cancelled Oct 2026 orders where the LMD partner raised the
return/cancel. Every call on each order was read against the package history. Denominator: 11,120
orders (FC 5,157 + DVS 5,963). Method, checks and fixes: `05-partner_funnel_oct26.md`.

| Set | Orders | Verdict codes (count) |
|---|---|---|
| `saved_orders` (first pass) | 260 | A 102 · D 70 · C 51 · B 31 · BD 6 |
| `later_orders` (second pass) | 623 | R 183 · N 132 · E 96 · C 81 · B 69 · D 36 · BD 15 · A 11 |
| `dvs_archived` (DVS cancel requests) | 45 | A 14 · AD 9 · R 6 · B 4 · C 4 · E 2 · BD 2 · N 2 · P 1 · D 1 |
| **Total** | **928** | |

Codes: **A** farmer said deliver, partner returned/cancelled anyway · **E** farmer asked for a later date,
partner returned before it · **AD** agent at the door, cancel minutes later (needs the recording) ·
**BD** farmer refused only after partner delay/refusal · **B** farmer said cancel at some point ·
**R** farmer never reached (family answered) · **N** farmer away / short of money · **C** not a real case
(already received, out of area, no stock, wrong number) · **D** unclear · **P** not saveable (DVS).

**Save lever per order** (all 928):

| Lever | Orders | Meaning |
|---|---|---|
| `not_reached` | 202 | Partner returned without speaking to the farmer |
| `cant_take_today` | 185 | Farmer could not take it that day; a dated hold would help |
| `cancel_after_yes` | 118 | **Fix 1** — farmer said yes, partner cancelled/returned anyway |
| `farmer_said_no` | 110 | Farmer refused — not a partner fault |
| `before_date` | 89 | **Fix 2** — returned before the date the farmer asked for |
| `wrong_area` | 65 | Address or serviceability problem |
| `not_saveable` | 61 | Nothing would have saved it |
| `not_clear` | 44 | Calls don't settle it |
| `at_door` | 43 | Agent at the door; needs the recording |
| `has_parcel` | 11 | Farmer already had the goods |

**Lost for sure = 207** (fix 1: 118 + fix 2: 89). This is after re-reading all 225 first-round "lost for
sure" orders against full transcripts: 193 confirmed, 22 weaker, 10 contradicted, and 20 moved out.
The proposed fix is to require the farmer's own confirmation (OTP or a connected call) before an LMD
partner can cancel or return.

**Caveats.** One reader (Claude), checked by the transcript re-read and a random 40 from other groups
(38 confirmed). The audit summaries alone over-call "lost", so always read the transcript. Status on
20 Nov: 1 order since delivered, 1 back in transit, 5 still requested.

---

## 4. Rebuilding the data

Needs BigQuery read access and `google-cloud-bigquery`. Most extract scripts take `--dry` / `--dry-run`
to print the scan size first — run that before any big pull.

| To rebuild | Run (from this folder) | Scan |
|---|---|---|
| Main call/order data | `python3 scripts/extract_lmd_data.py` (sub-parts: `items`, `sales`) | items ~3 GB, sales ~18 GB |
| Main dashboard | `build_sales_reads_data.py` → `build_goals_data.py` → `build_targets_data.py` → `build_goals_data.py` → `render_dashboard.py` | local only |
| Cancel requests | `extract_cancel_requests.py [--recording-times]` → `analyze_cancel_requests.py` | see `--dry-run` |
| Partner funnel | `extract_partner_funnel.py --from YYYY-MM-DD --to YYYY-MM-DD` → `build_partner_funnel.py` → `render_partner_funnel.py` | see `--dry-run` |
| Save an order | timelines scripts → (hand read) → `build_saved_orders.py` → `build_save_order_dashboard.py` | local, needs verdicts |
| Return risk | `extract_partner_funnel.py --out return_risk_nov ...` → `extract_order_extras.py --dir return_risk_nov` → `build_return_risk_snapshots.py --dir <folder>` → `analyze_return_risk.py [--test return_risk_nov]` (see each script's usage line) | extras ~1.9 GB |
