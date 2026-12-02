"""Merge per-shard reads (output/sd_reads/<day>_<k>.jsonl) into one file per day: output/reads_<day>.jsonl, and report completeness.
  /usr/bin/python3 -I scripts/merge_reads.py"""
import glob, json, os, collections as C
H = os.path.dirname(os.path.abspath(__file__)); O = os.path.join(H, "..", "output")
by = C.defaultdict(dict)
for f in sorted(glob.glob(os.path.join(O, "sd_reads", "*.jsonl"))):
    day, k = os.path.basename(f)[:-6].rsplit("_", 1)
    for l in open(f):
        r = json.loads(l); r["idx"] = int(k) * 50 + r["idx"]; by[day][r["idx"]] = r
# earlier reads of a day made before the sample plan (output/reads_early_<day>.jsonl): keep them, but drop any call that was read again in the plan
for f in glob.glob(os.path.join(O, "reads_early_*.jsonl")):
    day = os.path.basename(f)[len("reads_early_"):-6]
    seen = {r["call_id"] for r in by[day].values()}
    for l in open(f):
        r = json.loads(l)
        if r["call_id"] not in seen: r["idx"] = 10000 + r["idx"]; by[day][r["idx"]] = r
for day, rs in sorted(by.items()):
    with open(os.path.join(O, f"reads_{day}.jsonl"), "w") as w:
        for i in sorted(rs): w.write(json.dumps(rs[i], ensure_ascii=False) + "\n")
    print(day, len(rs), "reads")
