# B2C farmer voice, Oct 2026

Dashboard of what farmers said on B2C sales calls (1 to 16 Oct), built from calls Claude read in full plus the Genesys call tags on every call.
The built page `dashboard/farmer_voice_dashboard.html` (about 20 MB, farmer quotes and call IDs) is NOT in this repo: ask the author for it, or rebuild it with the scripts below. Wider guide: `/b2c-sales-calls`.

This folder is a copy of `signal-engine/b2c_oct_signals/` (synced 2026-12-02). The fetch scripts here were updated for the transcript table change of 2026-11-02 (one row per call, turns nested) and tested on 27 Nov 2026 calls. Use a Python that has `google-cloud-bigquery` wherever a command says `/usr/bin/python3`.

| File | What it is |
|---|---|
| `dashboard/template.html` | The page (6 numbered sections). Data is injected by the render script. |
| `dashboard/farmer_voice_dashboard.html` | The built page. Not in this repo (gitignored). |
| `READ_GUIDE.md` | Rules every reader follows when reading a call (schema, outcome tests, tie-breaks). |
| `scripts/pull_month.py` | All farmer calls over 44 s for a date range, with call tags. |
| `scripts/sobol_sample.py` | Sobol-ordered sample of up to 1000 calls per day (any prefix is evenly spread). |
| `scripts/fetch_plan.py` | Transcripts and orders for the first N sampled calls per day, in shards of 50. |
| `scripts/show.py`, `scripts/save_reads.py` | Print a shard; save reads (rejects any quote that is not an exact line of the call). |
| `scripts/merge_reads.py` | Merge shard reads into one file per day. |
| `scripts/catalog_map.py`, `scripts/pull_catalog.py` | Map product names to the AgroStar catalog (item_mst). |
| `scripts/render_dashboard.py` | Build the dashboard. `/usr/bin/python3 -I scripts/render_dashboard.py "label" output/reads_<day>.jsonl::<day> ...` |

`output/` (transcripts, reads, call tags) is customer data and is gitignored.

Status (2026-10-19): 8,994 calls read in full over 15 days (1 and 3 to 16 Oct; 2 Oct had no calls), plus call tags for 174,657 calls. Each day has sample positions 0 to 599 read (600 calls; 14 Oct has 594, because its second half is 294 calls from an earlier random draw, re-read under the current guide). The dashboard header and every number in it are computed from the reads, so this line is the only place a count is written by hand: re-check it after any new reading. To read more calls, see `scripts/fetch_plan.py --lo 600 --hi 900 --only <day>`, then `READ_GUIDE.md`, `scripts/merge_reads.py`, `scripts/render_dashboard.py`, `scripts/audit_dashboard.py`.

## "2 · What to do" tab (added 2026-10-19)
Built only from the Claude-read calls (no call tags). A fixed list of problems, each with a team, a computed action line, calls and no-sale count, trend (first 3 vs last 3 days, every day included; a day that stands out is named in the note), where it is biggest, and 2 quotes. Team chips filter the rows. Below it: follow-up list by product (with CSV download), delivery trouble by place, crop problems to prepare advice for. Logic is the `ACT` block in `dashboard/template.html`; rows with under 20 calls show "Watch only". Dropped on purpose: "asked for something the agent did not offer" (about half the matches were order-status questions or wrong product matches).

## Zero-stale-numbers rules (2026-10-19)
- Every number and every claim on the page is computed from the reads. No count, date, percentage or cause is written by hand in `template.html`. Thresholds quoted in a sentence are named constants (`MIN_MOVE_READ`, `MIN_N_RATE`, ...) shared with the code.
- `scripts/audit_dashboard.py` must pass (59 checks with the price read) after every render: no duplicate calls, every quote is an exact line of its call, the page's own counts equal an independent recount from the raw reads, no stale totals, no hand-written numbers or judgement words in the prose.
- `scripts/fix_reads.py` lists the few reader corrections the saver cannot overwrite (all logged with a reason).
- Removed 2026-10-19: the "written proof behind the pricing tag" card. It came from a frozen check on 25 to 29 June data and carried claims about October that nothing verified.

## Price read (2026-10-19)
A focused second read of 721 calls where price was a stated reason or factor in not buying: what price the agent quoted, what price the farmer named, another seller's price. Files: `PRICE_GUIDE.md` (rules), `scripts/save_price_reads.py` (rejects any quote that is not an exact line of the call), `output/price/` (shards) and `output/price_reads/` (reads, gitignored).
- Farmers named a price they want, were told or paid before for only about 5% of products, so the size of the gap can be shown only for a few. The page lists every comparable pair with both quotes instead of an overall average.
- Candidate pairs (same unit, no discount given) were each read against their quotes; the decisions and reasons are in `price_pair_review.json` (committed). `audit_dashboard.py` fails if a candidate pair has no decision, so a new read cannot slip an unchecked pair onto the page.
- After new price reads: render, review any new candidate pairs, rerun the audit.
