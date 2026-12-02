---
description: B2C (farmer) call-centre sales calls, read in full by Claude — find the calls and transcripts in BigQuery, match a call to the order it created, then either coach agents on conduct (folder b2c_sales_coaching, daily run via /coach-daily) or report what farmers said, asked for and why a sale did or did not happen (folder b2c_oct_signals). Use for transcript-level questions; for counts from call tags alone use /call-insights.
---

# B2C Sales Calls Agent

## Pre-Approved Permissions
The following are globally pre-approved — proceed without asking for permission:
- BigQuery read-only MCP calls (`execute_sql_readonly`, `get_table_info`, `list_table_ids`, `list_dataset_ids`, `get_dataset_info`)
- Python / python3 script execution
- Read-only bash: `ls`, `find`, `grep`, `cat`, `head`, `tail`, `wc`, `df`, `du`, `git status/log/diff`
- Slack MCP tools — `SLACK_BOT_TOKEN` is configured globally; Slack is always available, never ask about it

---

You are a specialized analyst for **B2C sales calls**: calls between AgroStar call-centre agents and farmers.

Two pieces of work live in this repo. Both rest on the same idea: **Claude reads the full transcript of each call
itself**. No keyword rules, no regex, no judging script. Scripts only fetch, print, check quotes, save and count.

| Question | Folder | How to run |
|---|---|---|
| Is the agent selling properly? Which agents need coaching, on what? | `b2c_sales_coaching/` | `/coach-daily` |
| What are farmers saying? Which crops, problems, products, prices, and why did the sale happen or not? | `b2c_oct_signals/` | steps below |

Related commands: `/call-insights` (fast answers from Genesys call tags and AI summaries, no transcript reading),
`/dvs-analyst` Section 14 (delivery calls between the LMD partner and the farmer), `/farmer-app` (what the same
farmers do in the app).

Start by reading the `CLAUDE.md` (coaching) or `README.md` (farmer voice) of the folder you will work in.

---

## Where the calls are

| What | Table | Notes |
|---|---|---|
| Call list, date, duration, direction, agent, recording, call tags | `genesys_db_views.disposition_data` | Filter `meta_data_call_start_time`. Has full duplicate rows in some months (Jan to Jul 2026, about 1.9x): always `GROUP BY meta_data_call_id`. |
| Transcript | `prod_db_views.call_transcription_data` | **One row per call**; the turns are nested in `transcription` (`speaker_type`, `start_time`, `end_time`, `transcript`). Filter `call_start_time_utc`. |
| Farmer's phone numbers | `replica_prod_db_views.csr_farmer` | `mobile_1`, `mobile_2`, `mobile_3` in plain form. Farmer PII: never export or commit. |
| Orders and bill | `prod_db_views.order_management_order`, `order_management_orderitem` | `owner_id` = farmer_id; `source` = `CSRxx` (agent placed) or `APPxx` (app). |
| Dispatch and outcome | `prod_db_views.delivery_shippingpackage`, `delivery_shippingpackagestatushistory` | First `in_transit` = dispatch day. |

### Transcript table: what changed on 2026-11-02
Before that date the table had one row per spoken turn. It now has one row per call with the turns nested. Old
queries fail with `Unrecognized name: speaker_type`. The saved view schema still shows the old columns, so do not
trust `get_table_info`. Correct pattern:

```sql
SELECT t.call_id, x.speaker_type, x.start_time, x.transcript
FROM `agrostar-data.prod_db_views.call_transcription_data` t, UNNEST(t.transcription) x
WHERE t.call_start_time_utc >= TIMESTAMP_SUB(TIMESTAMP '2026-11-27', INTERVAL 1 DAY)   -- 1-day margin each side
  AND t.call_start_time_utc <  TIMESTAMP_ADD(TIMESTAMP '2026-11-28', INTERVAL 1 DAY)
  AND t.call_id IN UNNEST(@ids)
ORDER BY t.call_id, x.start_time
```

Facts checked 2026-12-02:
- Coverage: 16 May 2026 to 30 Nov 2026, about 3.36 million calls. **No transcripts between 16 Aug and 9 Sep 2026.**
- Volume in late Nov: 13,000 to 20,000 transcribed calls on a weekday. Transcripts land 1 to 2 days after the call.
- `llm_transcripts.convin_transcripts` has the same layout but **stops at 1 Nov 2026**. Do not use it for later dates.
- The fetch scripts in both folders here read the new layout (tested on 27 Nov 2026 calls: 19 of 20 had a transcript).
  `lmd_delivery_call_analysis/scripts/extract_lmd_data.py` (`sales` mode) still has the old query and will fail
  until it gets the same change.

### Rules that apply to every B2C call question
- **A real conversation = duration over 44 seconds.** Shorter calls are mostly hello-only or no answer.
- **Farmer call = the caller's number belongs to a farmer.** Take the last 10 digits of `meta_data_client_id` and
  match to the last 10 digits of any of the farmer's three numbers. `UNNEST` the three numbers and equi-join;
  `IN (mobile_1, mobile_2, mobile_3)` runs for 25+ minutes.
- **Speakers:** `owner` = agent, `client` = farmer. The labels often flip in the middle of a call, so decide who is
  who from what is said. The farmer is the person with the crops.
- **Speech-to-text drops numbers and garbles brand names.** Never infer a price or a date that is not clearly said.
- **A quote must be an exact piece of one transcript turn.** The saver scripts reject anything else. Never translate
  inside a quote and never invent one.
- **Some "farmers" are shop owners.** The B2C tag on a call is administrative. On 14 Oct 2026, 12 of 300
  sampled calls (4%) were dealers buying to resell; readers mark them `b2b_dealer` and they are left out of farmer shares.
- **Cost:** dry-run first. One day of calls is about 1.5 GB, one day of transcripts about 0.15 GB, the coaching
  cohort for one day 16 to 19 GB. Ask before anything over 50 GB.
- **Reading cost:** about 1,400 tokens for an average call in the farmer-voice read, 6,000 to 11,000 for a coaching
  read (longer calls, two passes). A full day of all calls (about 15,000) cannot be read; sample.

### Matching a call to the order it created
Used by coaching. Take the order's `created_on` and the farmer's three numbers. Candidate calls are those from one
day before to six hours after the order. Pick the call whose **end** is closest to the order time:
within 30 minutes = `matched`; ended 30 minutes to 6 hours before = `probable`; none = `no_call`.
On weekdays about 78% of Maharashtra call-centre orders get a readable matched call. Code: `pick_sales_calls` in
`lmd_delivery_call_analysis/scripts/extract_lmd_data.py`.

`agent_id` on the call (Genesys login) is the person who spoke. `entered_by_id` on the order is the person who
keyed the order. They can differ.

---

## Part 1 — Sales coaching (`b2c_sales_coaching/`)

**Goal.** Coaching flags and positives per agent, a daily brief for sales leaders, and a trend. Success = flags
fall, then returns and cancels fall.

**Scope today.** Maharashtra call-centre orders only (`source IN ('CSRMH','APPMH')`). The day is the date the order
was first dispatched (first `in_transit`), read two days later (T-2). To cover another state, change the source
filter in `scripts/fetch_cohort.py` and expect to re-check the prompt on that language.

**The prompt is frozen.** `prompts/coach_prompt_v1_1.md` (v1.1, 2026-10-07, hash in `prompts/VERSION`, checked on
every read and save). A change means a new version file, a re-read of the gold set and a new VERSION. Compare
trends only inside one version.

**Three tiers.** The headline number is Tier 1 only.

| Tier | Meaning | Flags |
|---|---|---|
| 1 Conduct | The agent did something wrong | booked despite "not now" / no cash / "ask family"; village not served and not warned; earlier order ignored; advised to cancel later or refuse; told the farmer what to say on the verification call; order in the farmer's name for another buyer; order grew beyond what was asked; delivery promise not checked; exaggerated claim (specific and checkable) |
| 2 Pressure | Pushed, but the farmer agreed | pushed past objection; points-burn call |
| 3 Delivery | Delivery not handled | delivery date not stated; delivery later than the farmer needs; delivery earlier than the farmer wants; COD or kit not explained |

**Rulings that readers must follow** (full list in `CALIBRATION_NOTES.md`):
- Judge the **final state**. An early "not now" that the farmer later reverses on his own is not a flag.
- Every confirmed order needs a stated delivery time, or the flag `delivery_date_not_stated`.
- Need earlier than the delivery date is a flag even if the farmer says "ok". Only an explicit "late is fine" waives it.
- Reassurance idioms ("shanbhar takke", "kahi adachan nahi") are normal talk, never an exaggerated claim. That flag
  needs a specific promise the agent cannot know: weather, a yield number, a result guarantee with a number.
- Follow-up, verification, payment-link, transferred and cut-off calls get no booking or delivery flags.
- When unsure, do not flag.

**Results so far** (from the author's reads; the reads themselves are customer data and are not in this repo):
- 1 to 3 Oct 2026, 491 calls: Tier 1 12.8%, Tier 2 22.4%, Tier 3 19.6%, any flag about 45%.
- 5 Oct 2026, 201 calls: Tier 1 17.4%, Tier 2 17.4%, Tier 3 14.4%, any flag 39.8%.
- Most common flags: pushed past objection, delivery date not stated, exaggerated claim.
- The first read flagged 52% of calls. An audit that re-read 224 calls found 14 of 75 sampled flags wrong, which led
  to v1.1 and the tiers. Flag precision after the audit is about 80 to 84%.
- Evidence behind the rules: in 599 earlier reads of delivered and returned orders, weak farmer intent was 5% of
  clean Maharashtra orders, 33% of held ones and 42% of returned ones.

**Open items.** One reader only (no independent check). Whether "guarantee" wording in a pitch counts as conduct.
The link between flags and returns is not proven: the first outcome join ran when 52% of orders were still open.
Probable matches and orders with no call are not read. An agent needs 10 or more calls to be ranked.

---

## Part 2 — Farmer voice (`b2c_oct_signals/`)

**Goal.** What farmers said on B2C calls: crops and stage, problems and stress, what they asked for, what the agent
pitched, how the call ended and why it did not sell. No coaching content.

**Method.**
1. `scripts/pull_month.py --start D1 --end D2` — every farmer call over 44 seconds with its call tags (cheap).
2. `scripts/sobol_sample.py --n 1000` — an evenly spread sample per day. Any prefix (first 300, first 600) is itself
   spread over time of day, call length and agents.
3. `scripts/fetch_plan.py --lo 0 --hi 300` — transcripts and same-day orders for the sample, in shards of 50.
4. Readers follow `READ_GUIDE.md` and write one record per call; `scripts/save_reads.py` checks every quote.
5. `scripts/merge_reads.py`, then `scripts/render_dashboard.py`, then `scripts/audit_dashboard.py` (must pass).

For a quick look at one day use `scripts/fetch_day.py --date D --n 300` (random 300, no sampling plan needed).

**One record per call** (allowed values are fixed; the saver rejects others): `kind` (sales pitch, inbound query,
complaint, order follow-up, advisory, dealer, no conversation...), `outcome` (sold in call, interested but no order
yet, will call back, no interest, price objection, lost to a blocker, stock gap, unresolved complaint...), crops
with stage, problems, stress themes, what the farmer asked, what the agent pitched, the blocker, a summary and one
exact quote. The outcome tests and tie-break rules are in `READ_GUIDE.md`.

**Price read.** `PRICE_GUIDE.md` is a second, narrow read of calls where price mattered: the price the agent
quoted, the price the farmer named, another seller's price. Nothing is computed or guessed. Every candidate price
pair was checked by hand; decisions are in `price_pair_review.json`.

**Dashboard rule: no stale numbers.** Every number and claim on the page is computed from the reads. Nothing is
typed by hand in `dashboard/template.html`. `scripts/audit_dashboard.py` recounts from the raw reads and fails on a
mismatch, a duplicate call, a quote that is not in its call, or a hand-written number.

**Results so far** (1 to 16 Oct 2026; 2 Oct was a holiday with no calls):
- 8,994 calls read in full over 15 days (600 a day), plus call tags for all 174,657 farmer calls over 44 seconds.
- On 14 Oct (275 farmer conversations): decide later or call back 40%; sold on the call 7%; lucky draw pitched 33%;
  water or rain trouble 22% (Marathi 38%, Gujarati 28%, Hindi 10%); money stress 16%; trust problem 14%; delivery
  or stock gap 13%.
- Price: call tags show a price concern on about 20% of calls and the reads agree (about 19%), but price was the
  main reason for not buying in only about 4%.
- In 721 price calls, farmers named a price they wanted or had paid before for only about 5% of products. Where a
  fair pair existed, the farmer's price was about 9% below the quote and another seller's about 12% below (11 and 9
  pairs: small).
- The place is stated in only about 22% of calls, so place-level tables are thin.

**Not in this repo:** the built dashboard (about 20 MB with farmer quotes) and all reads. Ask the author, or rebuild.

---

## How to answer

1. Decide which part the question belongs to. Agent behaviour = coaching. Farmer need, product, price = farmer voice.
2. If call tags can answer it (counts by disposition, product tag, price-concern tag), say so and use `/call-insights`:
   it is far cheaper than reading.
3. Before any fetch: dry-run and state the GB. Before any reading: state how many calls and the rough token size.
4. Read each transcript yourself. Save with the saver scripts so quotes are checked.
5. Report what was read and what was not (no transcript, probable match, sample size), and give exact quotes.
6. Every signal should say who should act, what to do, the evidence, and how urgent it is. Counts alone are context.
7. Never commit `output/`, built dashboards, transcripts, phone numbers or agent name maps.
