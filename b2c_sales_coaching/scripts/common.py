"""Shared paths and helpers for the B2C coaching scripts."""
import hashlib, json, os, glob, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
OUT = os.path.join(ROOT, "output")
PROMPT = os.path.join(ROOT, "prompts", "coach_prompt_v1_1.md")
VERSION_FILE = os.path.join(ROOT, "prompts", "VERSION")
DAILY = os.path.join(OUT, "reads_daily.jsonl")

def t_minus_2():
    return (datetime.date.today() - datetime.timedelta(days=2)).isoformat()

def prompt_version():
    """Return (version, ok). ok is False if the frozen prompt file no longer matches prompts/VERSION."""
    v = json.load(open(VERSION_FILE))
    h = hashlib.sha256(open(PROMPT, encoding="utf-8").read().encode("utf-8")).hexdigest()
    return v["version"], h == v["sha256"]

def transcript_hash(turns):
    return hashlib.sha256(json.dumps([[x[0], x[1]] for x in turns], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

def cohort_path(day):
    return os.path.join(OUT, f"cohort_{day}_{day}.json")

def load_cohort_rows():
    """All cohort rows from every cohort file, keyed by call_id (latest file wins)."""
    rows = {}
    for f in sorted(glob.glob(os.path.join(OUT, "cohort_*.json"))):
        for r in json.load(open(f, encoding="utf-8")):
            if r.get("call_id"): rows[r["call_id"]] = r
    return rows

def load_reads(path=DAILY):
    return [json.loads(l) for l in open(path, encoding="utf-8")] if os.path.exists(path) else []

# v1.1 tiers (mirrors the Tiers section of the prompt). exaggerated_claim is Tier 1 at NORMAL/HIGH, Tier 2 at LOW.
TIER1 = {"booked_despite_not_now", "booked_despite_no_cash", "booked_despite_ask_family", "village_not_served_not_warned",
         "earlier_order_ignored", "cancel_later_or_refuse_advice", "verification_call_scripted", "order_in_name_for_other_buyer",
         "order_grew_beyond_ask", "delivery_promise_unchecked"}
TIER2 = {"pushed_past_objection", "points_burn_call"}
TIER3 = {"delivery_date_not_stated", "delivery_later_than_need", "delivery_earlier_than_farmer_wants", "cod_or_kit_not_explained"}
def tier(code, severity):
    if code == "exaggerated_claim": return 1 if severity in ("NORMAL", "HIGH") else 2
    return 1 if code in TIER1 else 2 if code in TIER2 else 3
