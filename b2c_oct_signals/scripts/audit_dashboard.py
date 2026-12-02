"""Audit the rendered dashboard against the raw reads. Run after every render:

  /usr/bin/python3 -I scripts/audit_dashboard.py output/reads_2026-10-01.jsonl::2026-10-01 ...     (same arguments as render_dashboard.py, without the label)

Checks (any FAIL exits 1):
  1. reads: no duplicate call_id, every call is in the day its shard says, every record has the required fields
  2. quotes: every quote is an exact substring of one transcript turn of that call (re-checked from the shard files)
  3. numbers: the page's own computed counts (written into #audit-json) equal an independent recount from the raw reads
  4. text: the rendered page has no stale totals or old hard-coded claims
Code only counts. It never classifies a transcript."""
import json, sys, os, re, glob, subprocess, collections as C
H = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(H, "..")
SRC = [a.split("::") for a in sys.argv[1:]]
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
fails, passes = [], []
def check(name, ok, detail=""):
    (passes if ok else fails).append(name + ((": " + detail) if detail and not ok else ""))
    print(("PASS  " if ok else "FAIL  ") + name + ((" - " + detail) if detail and not ok else ""))

# ---------- 1. reads ----------
calls = []
for path, date in SRC:
    for l in open(os.path.join(ROOT, path) if not os.path.isabs(path) else path):
        r = json.loads(l); r["_date"] = date; calls.append(r)
ids = [c["call_id"] for c in calls]
dup = [k for k, v in C.Counter(ids).items() if v > 1]
check("no call read twice", not dup, f"{len(dup)} duplicate call_id, e.g. {dup[:3]}")
need = ["idx", "lang", "kind", "crops", "problems", "stress", "asked", "pitched", "outcome", "summary", "quote", "call_id"]
bad = [c["call_id"] for c in calls if any(k not in c for k in need)]
check("every record has every required field", not bad, f"{len(bad)} records, e.g. {bad[:3]}")

# transcripts and start dates from every shard file we have
turns, start = {}, {}
for f in glob.glob(os.path.join(ROOT, "output", "sd", "*.json")) + glob.glob(os.path.join(ROOT, "output", "day_*.json")) + glob.glob(os.path.join(ROOT, "output", "shards", "*.json")):
    try: data = json.load(open(f))
    except Exception: continue
    for c in data if isinstance(data, list) else []:
        if isinstance(c, dict) and c.get("call_id") and c.get("transcript"):
            turns.setdefault(c["call_id"], [t[1] for t in c["transcript"]]); start.setdefault(c["call_id"], c.get("call_start", ""))
has_q = lambda c: any([c.get("quote")] + [x.get("quote") for k in ("problems", "stress", "asked") for x in c.get(k, [])])
nt = [c["call_id"] for c in calls if c["call_id"] not in turns and has_q(c)]
check("every read call that has a quote has its transcript on disk for re-checking", not nt, f"{len(nt)} missing, e.g. {nt[:3]}")
norm = lambda s: re.sub(r"\s+", " ", (s or "").strip().lower())
wrong_day = [c["call_id"] for c in calls if start.get(c["call_id"]) and start[c["call_id"]][:10] != c["_date"]]
check("every call sits on the day it was made", not wrong_day, f"{len(wrong_day)} calls, e.g. {wrong_day[:3]}")

# ---------- 2. quotes ----------
badq = []
for c in calls:
    tt = [norm(t) for t in turns.get(c["call_id"], [])]
    qs = [c.get("quote")] + [x.get("quote") for k in ("problems", "stress", "asked") for x in c.get(k, [])]
    for q in qs:
        if q and not any(norm(q) in t for t in tt): badq.append((c["call_id"], q[:50]))
check("every quote is an exact line from its call", not badq, f"{len(badq)} quotes not found, e.g. {badq[:2]}")

# ---------- 3. independent recount ----------
real = [c for c in calls if not (c["kind"] == "b2b_dealer" or c["outcome"] == "not_a_farmer") and c["outcome"] not in ("unclear", "no_conversation")]
shops = sum(1 for c in calls if c["kind"] == "b2b_dealer" or c["outcome"] == "not_a_farmer")
unclear = sum(1 for c in calls if not (c["kind"] == "b2b_dealer" or c["outcome"] == "not_a_farmer") and c["outcome"] in ("unclear", "no_conversation"))
pt = lambda c: {p["type"] for p in c["problems"]}; th = lambda c: {s["theme"] for s in c["stress"]}
has_order = lambda c: any(o["source"].startswith(("CSR", "APP")) for o in c.get("order_after_call", []))
LD = re.compile(r"lucky\s*draw|lucky-draw", re.I)
mine = {"n_all": len(calls), "n_real": len(real), "shops": shops, "unclear": unclear,
        "sold": sum(c["outcome"] == "sold_in_call" for c in real), "order": sum(has_order(c) for c in real),
        "sale_or_order": sum(c["outcome"] == "sold_in_call" or has_order(c) for c in real),
        "callback": sum(c["outcome"] in ("will_call_back", "undecided", "leaning_yes") for c in real),
        "water": sum("water_shortage" in pt(c) or "water" in th(c) for c in real), "rain": sum("excess_rain" in pt(c) or "weather" in th(c) for c in real),
        "money": sum("money" in th(c) for c in real), "trust": sum("trust" in th(c) or bool(pt(c) & {"promise_not_kept", "input_quality", "seed_quality"}) for c in real),
        "ld": sum(any(LD.search(x or "") for x in c.get("pitched", []) + c.get("offers", [])) for c in real),
        "delivery": sum("delivery" in pt(c) for c in real), "stock": sum("stock" in pt(c) or c["outcome"] == "no_sale_stock_gap" for c in real),
        "complaint_open": sum(c["outcome"] == "unresolved_complaint" for c in real), "interested": sum(c["outcome"] == "leaning_yes" for c in real),
        "decide_later": sum(c["outcome"] in ("will_call_back", "undecided") for c in real)}
per_day = {}
for c in calls:
    d = per_day.setdefault(c["_date"], [0, 0]); d[0] += 1
for c in real: per_day[c["_date"]][1] += 1

# render the page and read its own numbers
html = os.path.join(ROOT, "dashboard", "farmer_voice_dashboard.html")
dom = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=30000", "--dump-dom", "file://" + html], capture_output=True, text=True).stdout
m = re.search(r'<script type="application/json" id="audit-json">(\{.*?\})</script>', dom, re.S)
check("page ran and wrote its numbers", bool(m))
if m:
    A = json.loads(m.group(1))
    for k in ["n_all", "n_real", "shops", "unclear", "sold", "order", "sale_or_order", "callback", "water", "rain", "money", "trust", "ld", "delivery", "stock"]:
        check(f"page {k} = recount ({mine[k]})", A[k] == mine[k], f"page says {A[k]}, recount says {mine[k]}")
    pd = {d: [a, b] for d, a, b in A["days"]}
    check("per-day counts (all and real) = recount", pd == per_day, f"differs on {[d for d in per_day if pd.get(d) != per_day[d]][:4]}")
    rows = {t: (n, lost) for t, n, lost in A["actions"]}
    def row(prefix): return next((v for t, v in rows.items() if t.startswith(prefix)), None)
    cl = row("Complaint left open"); it = row("Farmer was interested"); dl = row("Farmer said")
    check("action 'complaint left open' = recount", cl and cl[0] == mine["complaint_open"], f"{cl} vs {mine['complaint_open']}")
    check("action 'interested, no order' = recount", it and it[0] == mine["interested"], f"{it} vs {mine['interested']}")
    check("action 'decide later' = recount", dl and dl[0] == mine["decide_later"], f"{dl} vs {mine['decide_later']}")
    check("no action row has more no-sale calls than calls", all(l <= n for _, n, l in A["actions"]))

# ---------- 4. stale text ----------
text = re.sub(r"<script.*?</script>", " ", dom, flags=re.S); text = re.sub(r"<style.*?</style>", " ", text, flags=re.S); text = re.sub(r"<[^>]+>", " ", text)
fm = lambda n: f"{n:,}"
cur = {fm(len(calls)), fm(len(real))}
old_totals = ["3,500", "4,500", "5,694", "5,096", "4,100", "3,900", "300 each", "600 each", "12 days", "14 Oct only"]
hits = [s for s in old_totals if s in text and s not in cur and not (s.startswith("±") and False)]
check("no stale totals or old hard-coded claims in the page text", not hits, f"found {hits}")
check("header names the current number of calls read", fm(len(calls)) in text, f"{fm(len(calls))} not found")
check("no 'undefined', 'NaN' or 'null' shown", not re.search(r"\bundefined\b|\bNaN\b|\bnull%|\[object", text))
# ---------- 5. no hand-written numbers or judgement words in the prose ----------
import html as _html
tpl = open(os.path.join(ROOT, "dashboard", "template.html"), encoding="utf-8").read()
body = tpl[tpl.index("<body>"):]; off = tpl[:tpl.index("<body>")].count("\n")
NUM = re.compile(r"(?<![\w#.\-/])\d[\d,\.]*\s*(%|percent|calls|days|farmers|crops|Oct|October|shards|points|pts|seconds)\b|\b\d+ (Oct|to \d)|Oct 2026|\b2026\b", re.I)
ALLOWED = ["44 seconds"]            # the data filter (calls longer than 44 seconds): a fact about the data, not a result
hard = []
for i, l in enumerate(body.split("\n"), 1):
    x = re.sub(r"\$\{[^{}]*(\{[^{}]*(\{[^{}]*\}[^{}]*)*\}[^{}]*)*\}", "", l); x = re.sub(r"'[^'\n]*'\s*:", "", x)
    m = NUM.search(x)
    if m and not l.strip().startswith(("//", "/*")) and "font-size" not in l and "rgba" not in l and m.group(0).strip() not in ALLOWED and "D.days" not in l[:60]:
        hard.append((i + off, m.group(0)))
check("template prose has no hand-written number, date or count", not hard, f"{len(hard)} places, e.g. {hard[:4]}")
prose = []
for mm in re.finditer(r'<(div|p|li|h2|details)[^>]*class="(story|howto|lead|note|callout|srclegend|sub)[^"]*"[^>]*>(.*?)</\1>', re.sub(r"<script.*?</script>", "", dom, flags=re.S), flags=re.S):
    prose.append(re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", mm.group(3)))).strip())
BANNED = ["Where it hurts most", "Marathi mostly", "most common worry", "The most common ending", "far higher", "older guide", "reader difference", "earlier round", "different reader", "holiday", "Sunday", "arrives November", "3221 finished", "no written proof", "has nothing for"]
bad = [(b, p_[:80]) for p_ in prose for b in BANNED if b in p_]
bad += [("'only' before a number", p_[:80]) for p_ in prose if re.search(r"\bonly \d|(^|[.!?] )Only \d", p_)]   # a judgement word placed on a computed figure
check("prose has no unexplained judgement or stale-claim wording", not bad, f"{bad[:3]}")
# ---------- 6. focused price reads ----------
PR = []
for f in sorted(glob.glob(os.path.join(ROOT, "output", "price_reads", "price_*.jsonl"))):
    PR += [json.loads(l) for l in open(f)]
if PR:
    sel = json.load(open(os.path.join(ROOT, "output", "price", "selected_call_ids.json")))
    ids_p = [r["call_id"] for r in PR]
    check("price reads: no call read twice", len(ids_p) == len(set(ids_p)), f"{len(ids_p) - len(set(ids_p))} duplicates")
    check("price reads: every selected call has a price read", set(sel) == set(ids_p), f"{len(set(sel) - set(ids_p))} missing, {len(set(ids_p) - set(sel))} extra")
    badq = []
    for r in PR:
        tt = [norm(t) for t in turns.get(r["call_id"], [])]
        for it in r["items"]:
            for key in ("quoted", "expected", "other_seller"):
                q = (it.get(key) or {}).get("quote")
                if q and not any(norm(q) in t for t in tt): badq.append((r["call_id"], key, q[:40]))
    check("price reads: every price quote is an exact line from its call", not badq, f"{len(badq)} not found, e.g. {badq[:2]}")
    nums = [(r["call_id"], key) for r in PR for it in r["items"] for key in ("quoted", "expected", "other_seller") if (it.get(key) or {}).get("amount") is not None and not (isinstance(it[key]["amount"], (int, float)) and it[key]["amount"] > 0)]
    check("price reads: every amount is a positive number", not nums, f"{nums[:3]}")
    noq = [(r["call_id"], key) for r in PR for it in r["items"] for key in ("quoted", "expected", "other_seller") if (it.get(key) or {}).get("amount") is not None and not (it[key].get("quote") or "").strip()]
    check("price reads: every amount has its own exact quote", not noq, f"{noq[:3]}")
    # independent recount of every price figure the page shows (same rules, written separately here)
    its = [it for r in PR for it in r["items"]]
    amt = lambda p: p.get("amount") if p and isinstance(p.get("amount"), (int, float)) and not isinstance(p.get("amount"), bool) else None
    nzs = lambda x: re.sub(r"\s+", " ", (x or "").strip().lower())
    REVF = os.path.join(ROOT, "price_pair_review.json"); REVD = {(r_["call_id"], r_["kind"], r_["item"]): r_ for r_ in (json.load(open(REVF)) if os.path.exists(REVF) else [])}
    def cands(key):
        o = []
        for r in PR:
            for k, i in enumerate(r["items"]):
                q, x = i["quoted"], i[key]
                if i["agent_response"] != "discount_given" and amt(q) is not None and amt(x) is not None and q.get("unit") and q.get("unit") == x.get("unit") and q.get("unit") != "other" and nzs(x.get("pack")) in ("", nzs(q.get("pack"))):
                    o.append((r["call_id"], k, i))
        return o
    qeCd, qoCd = cands("expected"), cands("other_seller")
    unrev = [(c, k) for c, k, _ in qeCd if (c, "expected", k) not in REVD] + [(c, k) for c, k, _ in qoCd if (c, "other_seller", k) not in REVD]
    check("price pairs: every candidate pair has a reviewed decision", not unrev, f"{len(unrev)} candidate pairs not reviewed in price_pair_review.json, e.g. {unrev[:2]}")
    stale = [k for k in REVD if k not in {(c, "expected", kk) for c, kk, _ in qeCd} | {(c, "other_seller", kk) for c, kk, _ in qoCd}]
    check("price pairs: every review decision matches a current candidate pair", not stale, f"{len(stale)} decisions without a pair")
    qe = [i for c, k, i in qeCd if REVD.get((c, "expected", k), {}).get("decision") == "include"]
    qo = [i for c, k, i in qoCd if REVD.get((c, "other_seller", k), {}).get("decision") == "include"]
    qeB = [i for i in qe if i["expected"]["amount"] < i["quoted"]["amount"]]; qoB = [i for i in qo if i["other_seller"]["amount"] < i["quoted"]["amount"]]
    def med(v):
        v = sorted(v); m = len(v) // 2
        return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2
    gap = lambda q, x: 100 * (q["amount"] - x["amount"]) / q["amount"]
    objv = ("too_costly", "cheaper_elsewhere", "wants_discount")
    mine_p = {"calls": len(PR), "items": len(its), "quoted": sum(amt(i["quoted"]) is not None for i in its), "expected": sum(amt(i["expected"]) is not None for i in its),
              "other": sum(amt(i["other_seller"]) is not None for i in its), "qeKnown": sum(amt(i["quoted"]) is not None and amt(i["expected"]) is not None for i in its),
              "qoKnown": sum(amt(i["quoted"]) is not None and amt(i["other_seller"]) is not None for i in its), "qeCand": len(qeCd), "qeLeft": sum(REVD.get((c, "expected", k), {}).get("decision") == "exclude" for c, k, _ in qeCd), "qeUnrev": sum((c, "expected", k) not in REVD for c, k, _ in qeCd), "qe": len(qe), "qeBelow": len(qeB), "qoCand": len(qoCd), "qoLeft": sum(REVD.get((c, "other_seller", k), {}).get("decision") == "exclude" for c, k, _ in qoCd), "qoUnrev": sum((c, "other_seller", k) not in REVD for c, k, _ in qoCd), "qo": len(qo), "qoBelow": len(qoB),
              "discountGiven": sum(i["agent_response"] == "discount_given" for i in its), "oneObj": sum(1 for r in PR if sum(i["farmer_view"] in objv for i in r["items"]) == 1),
              "medQe": med([gap(i["quoted"], i["expected"]) for i in qeB]) if len(qeB) >= 5 else None, "medQo": med([gap(i["quoted"], i["other_seller"]) for i in qoB]) if len(qoB) >= 5 else None}
    pg = A.get("price") if "A" in globals() and isinstance(A, dict) else None
    if pg:
        for k, v in mine_p.items():
            pv = pg.get(k)
            same = (pv is None and v is None) or (pv is not None and v is not None and abs(pv - v) < 1e-6)
            check(f"price figure {k} = recount ({v if v is None or not isinstance(v, float) else round(v, 1)})", same, f"page {pv}, recount {v}")
    else:
        check("page exposes its price figures", False, "no price block in the page")
print(f"\n{len(passes)} passed, {len(fails)} failed")
if fails: print("FAILED:\n- " + "\n- ".join(fails)); sys.exit(1)
