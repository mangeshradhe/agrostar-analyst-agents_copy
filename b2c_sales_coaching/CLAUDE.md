# B2C sales coaching (MH call-centre, CSRMH + APPMH)

Daily, Claude reads every sales-call transcript for orders first dispatched on T-2 and produces coaching flags
AND positives per agent, trends, and a leader brief. Goal: flags fall, then returns and cancels fall.
Separate from the LMD project (`../lmd_delivery_call_analysis/`), which only supplies outcomes later.

## Run it
`/coach-daily [YYYY-MM-DD]` (command in `../.claude/commands/coach-daily.md`). Resume-safe. Default day = today minus 2.
Wider guide to B2C call work (this folder and `../b2c_oct_signals/`): `/b2c-sales-calls`.

## Non-negotiables
- Claude reads each transcript itself, one at a time. No regex, no judging scripts, no background agents.
- Prompt `prompts/coach_prompt_v1_1.md` is FROZEN (v1.1, 2026-10-07, hash in `prompts/VERSION`; v1.0 file kept for history). Change = new version file + re-read of the gold set (`output/reads_calib.jsonl`, 32 calls) + new VERSION. Trends only within one version.
- Day = date of the order's FIRST `in_transit` (earliest across packages, 30-day lookback). Not the order date.
- Every confirmed order needs a stated delivery time or flag `delivery_date_not_stated`. A bare "ok" does not waive need-vs-delivery flags; "late is fine" does.
- Reassurance idioms ("shanbhar takke", "kahi adachan nahi") are never flags. `exaggerated_claim` = specific checkable promise only.
- Run BigQuery scripts with a Python that has `google-cloud-bigquery` (on the author's Mac that is `/usr/bin/python3`; change it to yours). Headline = Tier 1 conduct only (Tier 2 pressure, Tier 3 delivery shown beside it). Cohort query is about 16 GB per day: dry-run first, ask above 50 GB.

## Data caveats
- Transcript speakers are `owner` = agent, `client` = farmer; labels flip mid-call. STT drops numbers; never infer a price mismatch from missing digits.
- Quotes must be exact substrings of ONE turn (saver rejects otherwise).
- Transcripts: `prod_db_views.call_transcription_data` became one row per call on 2026-11-02 (turns nested in `transcription`). `fetch_cohort.py` here reads the new layout (tested 2026-12-02). Transcripts arrive 1 to 2 days after the call.
- Needs `../lmd_delivery_call_analysis/scripts/extract_lmd_data.py` (the call-matching function is shared with the LMD work).
- Match: order created ~ call end, via farmer's 3 mobiles. Weekday about 78% of orders readable; Sundays/holidays far fewer orders (40-110) and lower match. Probable matches and no-call orders are NOT read (decision pending).
- `agent_id` (Genesys login, in the form firstname.lastname) is the speaker; `entered_by_id` is the order entry user. Output is gitignored (customer data).

## Files
`prompts/` frozen prompt + VERSION | `scripts/` fetch_cohort, coach_next, save_read, build_brief, show_call, common
`output/` cohort_*.json, reads_daily.jsonl, reads_calib.jsonl, brief_D.md, coaching_data.json, daily_metrics.csv, daily_runs.jsonl
`CALIBRATION_NOTES.md` calibration log + rulings | `agent_map.csv` (optional: agent_id,agent_name,team_leader)

## Dashboard
`dashboard/template.html` (edit this) -> `scripts/render_dashboard.py` -> `dashboard/coaching_dashboard.html` + `coaching_transcripts.js` (keep together; gitignored, customer data). Open in a browser on the office network, NOT as a Claude Artifact (audio blocked). Tabs: Overview (verdict, KPIs, trend, funnel base, signals), Who to coach (ranked agents + playbook), Agents (heatmap + drawer), Calls (evidence cards, docked player that seeks to the quote). Re-render after every read batch. Writing aid: `scripts/save_compact.py` (compact reads -> same schema and checks).
Audio: recording path from disposition_data, played from R2 then 4 office servers (LMD approach). NOT verified from outside the office: R2 returned 404 for the 24-28 Sep recordings tested.

## Open commitments
- This folder is a copy of `signal-engine/b2c_sales_coaching/` (synced 2026-12-02). Reads, briefs and the built dashboard are customer data and stay on the author's machine: a new user starts with an empty `output/`.
- Team-leader mapping source (agent_map.csv); where briefs are delivered; whether to read probable matches.
- Log-only (not flags yet): welcome-kit line not explained; "do not return" advice. Candidate flag: order size vs stated need.
- Reading for the dashboard window 1-3 Oct is DONE (read 2026-10-06): 1 Oct 264 calls, 2 Oct 25, 3 Oct 202 (491 unique calls; 9 duplicate call_ids read once). Not read: probable matches (1 Oct 11, 2 Oct n/a, 3 Oct 5), no-call orders (1 Oct 60, 3 Oct 72). 4 Oct is only 2 of 17 read (not a target day). Dashboard re-rendered. Next: `/coach-daily` for new T-2 days.
- Outcome join is built (`scripts/fetch_outcomes.py`, `outcome_join.py`) but 1-3 Oct orders are still 52% open. Re-run about 2026-10-28; compare return/cancel of flagged vs unflagged orders.
- Agent coaching rank needs 10+ calls. Tier 1 is kept wide (12.8%); narrow version is 10.6%.
