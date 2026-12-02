---
description: Daily B2C sales coaching run for Maharashtra call-centre orders (CSRMH/APPMH). Fetches the orders first dispatched on T-2, then Claude reads every matched sales-call transcript itself with the frozen v1.1 prompt (three tiers; headline = Tier 1 conduct), saves checked reads and builds the coaching brief. Resume-safe. Optional argument: a date YYYY-MM-DD.
---

# /coach-daily — daily coaching read (T-2)

Project folder: `b2c_sales_coaching/` in this repo. Always `cd` there first. Read its `CLAUDE.md` once.
Interpreter: a Python that has `google-cloud-bigquery` (the scripts were written with `/usr/bin/python3 -W ignore`
on a Mac; a plain `python3` may not have the library). Auth: `gcloud auth application-default login`.
Argument: an optional date `YYYY-MM-DD` (the day orders were FIRST dispatched = first `in_transit`). Default is T-2:
`date -v-2d +%Y-%m-%d` on a Mac.

## Non-negotiable rules
- **You read every transcript yourself, in this chat, one call at a time.** No regex, no keyword rules, no scripts that judge, no forked or background agents. Scripts only fetch, show, check quotes, save and count.
- The prompt is the ground rule: **read `prompts/coach_prompt_v1_1.md` in full at the start of every run** and follow it exactly. It is frozen (v1.1). Never edit it. If `coach_next.py` prints `PROMPT CHANGED`, stop and tell the user.
- Never use the delivery outcome, AI summary, disposition data or other calls when reading.
- Every confirmed order needs a stated delivery time or flag `delivery_date_not_stated`. A bare "ok" does not waive a need-vs-delivery flag; the farmer saying "late is fine" does.
- Reassurance idioms ("shanbhar takke", "kahi adachan nahi") are never flags.
- When unsure, do not flag (note it in `other_notable`, confidence LOW).

## Steps
1. **Date.** Work out D (argument or T-2). Say it.
2. **Cohort (skip if `output/cohort_D_D.json` exists).** Run `scripts/fetch_cohort.py --date D --dry-run` and tell the user the GB (usual: 16 to 19 GB for the cohort, plus up to 1.5 GB for transcripts). If it is above 50 GB, stop and ask. Otherwise run `scripts/fetch_cohort.py --date D`. Report: orders, matched, probable, no call. Weekdays are about 350-520 orders, Sundays and holidays about 40-110.
3. **Status.** `scripts/coach_next.py --date D --status`. Report how many calls will be read and tell the user the expected size (about 6-8K tokens per call, so a weekday is 2.5 to 4 million tokens).
4. **Read the prompt file** if not already read this session.
5. **Loop until `ALL DONE`:**
   - `scripts/coach_next.py --date D` prints the next unread call (bill + numbered turns).
   - Read the whole call. Write the JSON read (schema in the prompt, with `risk` on every flag and a `promises` list incl. a `delivery_date` entry) to a scratch file `<call_id>.json` outside the repo.
   - `scripts/save_read.py <call_id> <file>` (tag defaults to `daily`). On `REJECTED`, fix the read honestly (correct the quote from the transcript, or drop the flag) and save again. Never invent a quote.
   - Do one call fully before printing the next. Keep going without asking between calls.
6. **If the context gets compacted or the session ends, nothing is lost**: run `/coach-daily` again; `coach_next.py` skips calls already saved.
7. **When `ALL DONE`:** run `scripts/build_brief.py --date D`. Show the headline numbers (calls read, flagged calls, flags per 100, the share with no delivery time, flags by code, calls needing an audio check) and the brief path `output/brief_D.md`. Do NOT send it anywhere unless the user asks.
8. **Report plainly:** what was read, what was not (probable matches, no call, matched without transcript), and anything odd (a prompt hash problem, many rejected reads, a day with far fewer orders than usual).

## Files
- `prompts/coach_prompt_v1_1.md` + `prompts/VERSION` (frozen; hash checked on every call and every save)
- `scripts/fetch_cohort.py`, `coach_next.py`, `save_read.py`, `build_brief.py`, `common.py`
- `output/reads_daily.jsonl` (all reads, with day, agent, order, prompt version), `output/brief_D.md`, `output/coaching_data.json`, `output/daily_metrics.csv`, `output/daily_runs.jsonl` (all gitignored: customer data, never commit)
- optional `agent_map.csv` (`agent_id,agent_name,team_leader`, gitignored) groups the brief by team leader; without it everyone is in one group and named from the Genesys login.

## Know before you start
- Transcripts reach BigQuery 1 to 2 days after the call, which is why the day is T-2. A newer day will show many "matched, no transcript" calls.
- A new user has an empty `output/`. The gold set of 32 calibration reads and the October reads are not in this repo (customer data); ask the author if you need them to compare trends.
- The dashboard (`scripts/render_dashboard.py`) plays call audio only on the office network.
