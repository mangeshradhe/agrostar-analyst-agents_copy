# Farmer App analysis: file index

Starter kit for questions about the AgroStar Farmer App (B2C). Use it through `/farmer-app`.

| File | What it is |
|---|---|
| `CLAUDE.md` | Short rule sheet: which tables, query rules, caveats, open items |
| `../.claude/commands/farmer-app.md` | The `/farmer-app` command: full guide to tables, events, joins and app size |
| `sql/01_active_farmers_dau_wau_mau.sql` | Active farmers per day, per week, per month |
| `sql/02_one_day_event_snapshot.sql` | One day of the main events (open, quiz, product view, add to bag, order request) |
| `sql/03_new_profiles_by_source.sql` | New farmer profiles per day by app / call centre / B2B |

Every query was run on 2026-12-02. The header of each file gives the scan size and the result seen that day.
No farmer-level data is stored in this folder. Do not add any.
