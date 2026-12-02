"""Print the next unread call for a day (T-2 by default), or ALL DONE. Resume-safe: a call is skipped if it is already in
output/reads_daily.jsonl with the same transcript hash and prompt version. Reads only matched calls that have a transcript.
  /usr/bin/python3 -W ignore scripts/coach_next.py [--date YYYY-MM-DD] [--status]
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import t_minus_2, cohort_path, load_reads, transcript_hash, prompt_version
ap = argparse.ArgumentParser(); ap.add_argument("--date"); ap.add_argument("--status", action="store_true"); ap.add_argument("--n", type=int, default=1, help="print the next N calls")
a = ap.parse_args(); day = a.date or t_minus_2()
ver, ok = prompt_version()
if not ok:
    print(f"PROMPT CHANGED: prompts/coach_prompt_v1.md no longer matches prompts/VERSION ({ver}). Do not read. "
          "A prompt change needs a new version file, a gold-set re-read and a new VERSION."); sys.exit(2)
path = cohort_path(day)
if not os.path.exists(path):
    print(f"NO COHORT FILE for {day}. Run: /usr/bin/python3 -W ignore scripts/fetch_cohort.py --date {day}"); sys.exit(3)
rows = json.load(open(path, encoding="utf-8"))
done = {(r["call_id"], r.get("transcript_hash"), r.get("prompt_version")) for r in load_reads()}
queue = sorted([r for r in rows if r["match"] == "matched" and r["transcript"]], key=lambda r: r["order_id"])
todo = [r for r in queue if (r["call_id"], transcript_hash(r["transcript"]), ver) not in done]
n_prob = sum(r["match"] == "probable" for r in rows); n_nocall = sum(r["match"] == "no_call" for r in rows)
if a.status or not todo:
    print(f"{day}: {len(rows)} orders, {len(queue)} readable (matched + transcript), {len(queue)-len(todo)} read, {len(todo)} left; "
          f"not read: {n_prob} probable match, {n_nocall} no call")
    if not todo: print("ALL DONE")
    sys.exit(0)
for k, r in enumerate(todo[:a.n]):
    print(f"==== DAY {day}  |  {len(queue)-len(todo)+k+1} of {len(queue)}  |  {len(todo)-k-1} after this one")
    print(f"call_id={r['call_id']}  duration={r['duration_sec']}s  prompt={ver}")
    print("BILL:", json.dumps(r["bill"], ensure_ascii=False))
    for n, t in enumerate(r["transcript"], 1):
        print(f"[{n}] {t[0]}: {t[1]}")
