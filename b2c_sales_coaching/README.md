# B2C sales coaching: file index

| File | What it is |
|---|---|
| `CLAUDE.md` | Agent index: rules, caveats, open items |
| `CALIBRATION_NOTES.md` | Calibration rounds, held-out test, user rulings (delivery time, waiver, idioms) |
| `prompts/coach_prompt_v1_1.md`, `prompts/VERSION` | Frozen v1.1 read prompt (tiers, Rule 7) and its hash; `coach_prompt_v1.md` = old v1.0 |
| `scripts/audit_view.py`, `scripts/patch_flags.py`, `output/audit_v1_1_decisions.txt` | 7 Oct audit: reading aid, patch tool, every keep/drop decision |
| `scripts/fetch_cohort.py` | T-2 cohort: orders, bill, sales call, transcript (`--dry-run` first) |
| `scripts/coach_next.py` | Next unread call for a day (resume-safe, checks prompt hash) |
| `scripts/save_read.py` | Quote and consistency check, then saves a read with day/agent/version |
| `scripts/build_brief.py` | Daily brief, incremental metrics, dashboard data |
| `scripts/show_call.py`, `scripts/common.py` | Viewer for calibration files; shared helpers |
| `../.claude/commands/coach-daily.md` | The `/coach-daily` command |
| `output/` | Data and briefs (gitignored, customer data) |
