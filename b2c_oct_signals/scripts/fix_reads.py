"""Apply the few corrections readers flagged but could not save (the saver never overwrites a saved record).
Every fix is listed here with the reason, and applied to output/sd_reads/<day>_<k>.jsonl (then run merge_reads.py).
  /usr/bin/python3 -I scripts/fix_reads.py
Only 'place' is corrected here: a place that the call does not say is set back to "not stated"."""
import json, os
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(H, "..", "output", "sd_reads")
FIXES = [  # (shard, idx in shard, field, expected current value, new value, reason)
    ("2026-10-09_06", 29, "place", "Madhya Pradesh", "not stated", "reader: transcript does not clearly say it"),
    ("2026-10-05_09", 9, "place", "Gandhinagar, Gujarat", "not stated", "reader: that is the agent's office, not the farmer's place"),
    ("2026-10-10_07", 44, "place", None, "not stated", "reader: place guessed from garbled text"),
]
for shard, idx, field, was, new, why in FIXES:
    p = os.path.join(R, shard + ".jsonl"); rows = [json.loads(l) for l in open(p)]
    for r in rows:
        if r["idx"] == idx:
            cur = r.get(field)
            if cur == new: print("already fixed", shard, idx); break
            if was is not None and cur != was: print("SKIP (value differs)", shard, idx, repr(cur)); break
            print("fix", shard, idx, field, repr(cur), "->", repr(new), "|", why); r[field] = new
    open(p, "w").write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
