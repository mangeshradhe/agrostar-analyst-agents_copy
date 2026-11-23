"""
Call time for audits that did not link to a call-log row (mostly November calls -- the
call log ends 1 Nov). The S3 recording lands ~3.3 min after the call ends (checked against
the call log, 2026-10-27), so call end = Last-Modified (+5:30 to IST) - 3.3 min.
HEAD requests only -- no audio is downloaded. Incremental: skips calls already fetched.

In:  output/partner_funnel/audits.json
Out: output/partner_funnel/recording_times.json  {call_id: call_end_ist_iso | null}
Usage: python3 scripts/fetch_recording_times.py [--dir partner_funnel]
"""
import datetime as dt
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime

SUB = sys.argv[sys.argv.index("--dir") + 1] if "--dir" in sys.argv else "partner_funnel"   # folder under output/
DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output", SUB)
OUT = os.path.join(DIR, "recording_times.json")


def head(a):
    try:
        req = urllib.request.Request(a["rec_url"], method="HEAD")
        lm = parsedate_to_datetime(urllib.request.urlopen(req, timeout=20).headers["Last-Modified"])
        end = lm.replace(tzinfo=None) + dt.timedelta(hours=5, minutes=30) - dt.timedelta(minutes=3.3)
        return a["call_id"], end.isoformat(timespec="seconds")
    except Exception:
        return a["call_id"], None


def main():
    audits = json.load(open(os.path.join(DIR, "audits.json"), encoding="utf-8"))
    done = json.load(open(OUT)) if os.path.exists(OUT) else {}
    todo = [a for a in audits if not a["call_end"] and a.get("rec_url") and done.get(a["call_id"]) is None]
    print(f"to fetch: {len(todo):,}")
    with ThreadPoolExecutor(32) as ex:
        for cid, t in ex.map(head, todo):
            done[cid] = t
    json.dump(done, open(OUT, "w"))
    print(f"have times for {sum(1 for v in done.values() if v):,} of {len(done):,}")


if __name__ == "__main__":
    main()
