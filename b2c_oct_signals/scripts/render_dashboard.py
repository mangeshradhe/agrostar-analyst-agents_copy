"""Build dashboard/farmer_voice_dashboard.html from Claude's reads. Code only COUNTS and GROUPS Claude's labels;
it never reads transcripts.  One or more days can be passed, each as  reads_file::YYYY-MM-DD

  /usr/bin/python3 -I scripts/render_dashboard.py "14 Oct 2026" output/reads_2026-10-14.jsonl::2026-10-14

Edit dashboard/template.html for look and feel."""
import json, sys, os, re, collections as C, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalog_map as CM
label = sys.argv[1]
SRC = [a.split("::") for a in sys.argv[2:]]

# --- grouping of the product labels Claude wrote (first match wins) ---
GROUPS = [
 ("Referral gift (bring farmers, get a gift)", ["refer", "joining", "joined farmer", "adding farmer", "table fan for"]),
 ("Lucky draw offer", ["lucky draw"]),
 ("Wheat seed", ["wheat"]),
 ("Mustard seed", ["mustard"]),
 ("Tarpaulin", ["tarpaulin"]),
 ("Spray pump", ["pump", "sprayer"]),
 ("Fertiliser and manure", ["sanchaar", "bhumika", "manure", "organic", "sulf", "fertili", "humic", "npk", "potash", "calcium", "boron", "dap", "micronutrient"]),
 ("Crop-protection and spray products", ["nutripro", "stellar", "stelar", "tonic", "crop-protection", "flowering", "pendimethalin", "herbicide", "insecticide", "fungicide", "medicine", "mandoz", "amaze", "florence", "rapigen", "rx 505", "arex", "regent", "tmt", "power gel", "faster", "spray"]),
 ("Torch (gift)", ["torch", "headlight"]),
 ("Other seed (pea, onion, cumin, vegetables, maize ...)", ["maize", "okra", "cumin", "new variety", "new crop variety", "pea seed", "onion seed", "cauliflower", "tomato", "watermelon", "gram seed", "chilli", "spinach", "seed"]),
 ("Price and payment offers", ["discount", "pay on delivery", "cashback", "coupon", "welcome points", "return policy", "commission", "sachet", "off ", "payment", "points"]),
]
def group(label):
    l = label.lower()
    for g, keys in GROUPS:
        if any(k in l for k in keys): return g
    return "Other"

BUCKET = {
 "sold_in_call": "Sold on the call", "leaning_yes": "Interested, no order yet",
 "will_call_back": "Will decide or call back", "undecided": "Will decide or call back",
 "objection_price": "Price held them back",
 "lost_blocker": "Lost to delivery, stock or credit", "no_sale_stock_gap": "Lost to delivery, stock or credit",
 "no_interest": "Not interested now", "no_sale": "Not interested now", "no_sale_short_call": "Not interested now",
 "no_sale_advisory": "Advice or follow-up, no sale pitched", "no_sale_followup": "Advice or follow-up, no sale pitched",
 "unresolved_complaint": "Complaint left open",
}
CROPFIX = {"pearl millet (bajra)": "Bajra (pearl millet)", "pigeon pea (tur)": "Tur (pigeon pea)", "orange (citrus)": "Orange (citrus)",
           "fenugreek (methi)": "Fenugreek (methi)", "sorghum (jowar)": "Jowar (sorghum)", "crop not named": "Crop not named",
           "rabi crops": "Rabi crops", "all crops": "All crops", "winter crop": "Winter crop"}
NOT_CROPS = {"all crops", "rabi crops", "winter crop", "crop not named", "tarpaulin", "spray pump", "torch battery", "sulfur", "order", "copper fungicide", "sanchaar"}
PTYPE = {"water_shortage": "Not enough water or rain", "excess_rain": "Too much rain or waterlogging", "seed_quality": "Seed quality",
         "low_yield": "Low yield", "stock": "Seed or product not available", "disease": "Crop disease", "pest": "Pests",
         "weed": "Weeds", "nutrition": "Growth or nutrient trouble", "input_quality": "Product did not work or failed",
         "delivery": "Delivery trouble: order late, missing, cancelled or not delivered to the village", "promise_not_kept": "Promise or gift not kept", "other": "Other problem"}
THEME = {"money": "Short of money, or prices feel too high", "trust": "Lost trust in the company or its products", "water": "Water", "weather": "Bad weather or untimely rain", "market_price": "Low selling price for their produce",
         "too_many_calls": "Too many calls, or calls where nobody speaks", "labour": "Labour shortage"}
PRICE_WORDS = re.compile(r"costly|expensive|too high|price|rate|cheap|too much|discount|credit", re.I)
COMP_WORDS = re.compile(r"pioneer|shriram|303|local shop|local dealer|another company|other company|from elsewhere|elsewhere|market|red shop|local store|nearby", re.I)
MINORD = re.compile(r"minimum order|min order|must reach rs 1,000|orders need to reach|rs 1,000", re.I)


# --- crop names: readers spelled the same crop many ways; fold them to one name each (labels only; never invents a crop) ---
CANON = [
 ("Mustard", ["mustard", "sarson", "rayda", "rayado", "rayada", "rayade", "rai ", "kasper"]),
 ("Wheat", ["wheat", "gehun", "gehu", "gahu"]),
 ("Cotton", ["cotton", "kapas", "kapus", "narma", "kapaas"]),
 ("Paddy (rice)", ["paddy", "dhan", "dangar", "rice", "bhat"]),
 ("Maize", ["maize", "makka", "makki", "makadi", "corn"]),
 ("Soybean", ["soybean", "soyabean", "soya", "shoyabin", "soy bean"]),
 ("Tur (pigeon pea)", ["pigeon", "tuvar", "tuar", "toor", "tur ", "tur(", "arhar", "tuver"]),
 ("Gram (chickpea)", ["gram", "chana", "chickpea", "harabhara", "harbhara", "dollar"]),
 ("Pea", ["peas", "pea ", "matar", "pea"]),
 ("Bajra (pearl millet)", ["bajra", "bajri", "pearl millet"]),
 ("Jowar (sorghum)", ["jowar", "sorghum", "jvari", "jwari"]),
 ("Onion", ["onion", "pyaj", "kanda", "pyaz"]),
 ("Groundnut", ["groundnut", "mugfali", "mungfali", "mugali", "dungali", "peanut", "bhuimug"]),
 ("Cumin", ["cumin", "jira", "jeera"]),
 ("Potato", ["potato", "batata", "aloo"]),
 ("Sugarcane", ["sugarcane", "ganna"]),
 ("Moong (green gram)", ["moong", "mung", "mug "]),
 ("Chilli", ["chilli", "chili", "mirchi", "marachi", "mirch"]),
 ("Castor", ["castor", "arandi", "erandi"]),
 ("Garlic", ["garlic", "lahsun", "lasun"]),
 ("Turmeric", ["turmeric", "halad", "haldi"]),
 ("Tomato", ["tomato"]), ("Brinjal", ["brinjal", "baingan", "vangi", "eggplant"]), ("Okra", ["okra", "bhindi", "bhinda"]),
 ("Cluster bean (guar)", ["guar", "guvar", "gavar", "gvar", "cluster"]), ("Tobacco", ["tobacco", "tamaku"]),
 ("Fenugreek (methi)", ["fenugreek", "methi"]), ("Coriander", ["coriander", "dhania"]), ("Cauliflower", ["cauliflower", "gobhi", "phool"]),
 ("Cabbage", ["cabbage"]), ("Radish", ["radish", "muli"]), ("Sesame", ["sesame", "til "]), ("Lentil", ["lentil", "masoor"]),
 ("Spinach", ["spinach", "palak"]), ("Lucerne", ["lucerne", "rajko"]), ("Banana", ["banana"]), ("Mango", ["mango"]),
 ("Urad (black gram)", ["urad"]), ("Ragi", ["ragi"]), ("Carrot", ["carrot"]), ("Cucumber", ["cucumber"]), ("Lemon", ["lemon"]),
 ("Guava", ["guava"]), ("Pomegranate", ["pomegranate"]), ("Watermelon", ["watermelon"]), ("Grapes", ["grape"]), ("Marigold", ["marigold"]),
 ("Isabgol", ["isabgol"]), ("Moringa", ["moringa", "sahjan", "drumstick"]), ("Beans", ["bean"]), ("Bottle gourd", ["bottle gourd", "lauki", "kaddu"]), ("Fodder", ["fodder", "napier"]), ("Rose", ["rose", "gulab"]),
]
JUNK = re.compile(r"garbled|previous|orchard|mandvi|mandavi|dadar|jariya|diveola|^bali$|unclear|not named|not stated|as heard|unnamed|not clear|crop not|name unclear|unspecified|not said|^been|seed crop|current crop|main crop|kharif crops?$|rabi|winter|all crops|^order|^current|^vegetables?$|^fruit", re.I)
def canon_crop(raw):
    r = (raw or "").strip()
    if not r or r in ("—", "-"): return None
    low = " " + r.lower() + " "
    for name, keys in CANON:
        if any((" " + k.strip() + " " in low) or (len(k.strip()) >= 4 and k.strip() in low) for k in keys): return name
    if JUNK.search(r): return None
    base = re.sub(r"\(.*?\)", "", r).strip()
    return base.capitalize() if base and len(base) > 2 else None

STAGE_ORDER = ["Not growing it now", "Planning or about to sow", "Just sown or germinating", "Growing", "Flowering, pods or fruit", "Harvest time", "Already harvested or finished", "Stage not clear"]
def stage_bucket(x):
    t = (x or "").lower()
    if not t or t in ("—", "-"): return None
    R = [("Not growing it now", r"not (growing|sowing|planting|sown)|no crop|not planned|nothing (planted|sown)|won.t (grow|sow)|does not grow|not this season|fallow|empty"),
         ("Already harvested or finished", r"harvested|after harvest|finished|completed|picked|threshed|sold|done|over\b|ended|last season|previous"),
         ("Harvest time", r"harvest|ready|picking|cutting|maturity|mature|ripe|reaping|dry"),
         ("Flowering, pods or fruit", r"flower|boll|pod|grain|fruit|heading|bud|bloom|ear |tassel|tuber"),
         ("Just sown or germinating", r"just sown|sown|sowed|sowing (done|started|today)|germinat|emerg|seedling|nursery|transplant|week|days? old|planted|sprout"),
         ("Planning or about to sow", r"will sow|to sow|plan|about to|next|want|prepar|soon|intend|going to|later|after|decid|waiting|land"),
         ("Growing", r"grow|vegetative|tiller|standing|irrigat|spray|crop is|young|small|stage|month")]
    import re as _re
    for name, rx in R:
        if _re.search(rx, t): return name
    return "Stage not clear"

def wilson(k, n):
    if not n: return (0, 0)
    z = 1.96; p = k / n
    d = 1 + z * z / n; c = p + z * z / (2 * n); m = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** .5)
    return ((c - m) / d, (c + m) / d)

calls = []
for path, date in SRC:
    for l in open(path):
        r = json.loads(l); r["date"] = date; calls.append(r)
calls.sort(key=lambda r: (r["date"], r["idx"]))

def text_of(r):
    return " ".join([r.get("summary", ""), r.get("blocker") or ""] + [p["text"] for p in r.get("problems", [])] + [s["text"] for s in r.get("stress", [])] + r.get("pitched", []))

out = []
for r in calls:
    d = dict(r)
    d["lang"] = (r.get("lang") or "Other")[:1].upper() + (r.get("lang") or "Other")[1:]
    d["is_shop"] = r["kind"] == "b2b_dealer" or r["outcome"] == "not_a_farmer"
    d["is_unclear"] = r["outcome"] in ("unclear", "no_conversation")
    d["is_real"] = not d["is_shop"] and not d["is_unclear"]
    d["bucket"] = BUCKET.get(r["outcome"], "Shop owner, not a farmer" if d["is_shop"] else "Unclear or not a farming talk")
    ACR = {"tmt", "nx", "gr", "dm", "sm", "wsp", "wsf", "led", "pgr", "cm007", "hy."}
    def disp_name(n):
        head, sep, tail = n.partition(" (")
        head = re.sub(r"(^|[\s-])([a-z])", lambda m: m.group(1) + m.group(2).upper(), head)
        n = head + sep + tail
        return " ".join(w.upper() if w.lower() in ACR else w for w in n.split(" ")).replace("Hy.", "Hy.")
    def fams(labels):
        items, fam, offers, unm = {}, set(), set(), []
        for lab in labels:
            hit = [h for h in CM.item_for(lab) if "deposit" not in (h.get("group") or "").lower()]
            if hit:
                for it in hit: it = {**it, "name": disp_name(it["name"])}; items[it["name"]] = it; fam.add(it["family"])
            elif CM.is_offer(lab):
                offers.add("Lucky draw offer" if re.search("lucky draw", lab, re.I) else "Other offers, gifts and payment terms")
            else: unm.append(lab)
        return sorted(items.values(), key=lambda x: x["name"]), sorted(fam | offers), unm
    d["pitch_items"], d["pitch_groups"], d["pitch_unmatched"] = fams(r.get("pitched", []))
    d["ask_items"], d["ask_groups"], d["ask_unmatched"] = fams([a["product"] + " " + a.get("note", "") for a in r.get("asked", [])])
    cc = [(canon_crop(c[0]), c[1]) for c in r["crops"] if c[0].lower() not in NOT_CROPS]
    # which product a price objection was about: named in the reason text > the one product the farmer asked about > the one product pitched > unclear
    reason_txt = (r.get("blocker") or "") + " " + " ".join(x["text"] for x in r.get("stress", []) if x["theme"] in ("money", "market_price"))
    named = []
    for h in CM.item_for(reason_txt):
        if "deposit" in (h.get("group") or "").lower(): continue
        nm = disp_name(h["name"]); named.append({"name": nm, "family": h["family"]})
    names_p = {i["name"]: i for i in d["pitch_items"]}; names_a = {i["name"]: i for i in d["ask_items"]}
    if named: d["price_items"], d["price_attr"] = named, "named in the reason"
    elif len(names_a) == 1: d["price_items"], d["price_attr"] = list(names_a.values()), "the one product the farmer asked about"
    elif len(names_p) == 1: d["price_items"], d["price_attr"] = list(names_p.values()), "the one product pitched"
    else: d["price_items"], d["price_attr"] = [], ("several products pitched, not clear which" if len(names_p) > 1 else "no product named")
    d["crop_names"] = sorted({n for n, _ in cc if n})
    d["stages"] = {n: st for n, st in cc if n}
    d["stage_b"] = {n: stage_bucket(st) for n, st in cc if n}
    def missing(p):
        txt = p["text"] + " " + p.get("crop", "")
        it = CM.item_for(txt)
        if it: return it[0]["name"]
        sg = CM.seed_group(txt)
        if sg: return sg.capitalize() + " seed"
        c = (p.get("crop") or "").strip()
        return (c.capitalize() + " (item not named)") if c and c.lower() not in ("crop not named", "—", "-") else "Item not named"
    d["problems_l"] = [{**p, "crop": (canon_crop(p.get("crop")) or ""), "type_label": PTYPE.get(p["type"], p["type"]), **({"missing": missing(p)} if p["type"] == "stock" else {})} for p in r.get("problems", [])]
    d["stress_l"] = [{**s, "theme_label": THEME.get(s["theme"], s["theme"])} for s in r.get("stress", [])]
    ptypes = {p["type"] for p in r.get("problems", [])}; themes = {s["theme"] for s in r.get("stress", [])}
    txt = text_of(r)
    d["has_order"] = any(o["source"].startswith(("CSR", "APP")) for o in r.get("order_after_call", []))
    d["f_water"] = "water_shortage" in ptypes or "water" in themes
    d["f_rain"] = "excess_rain" in ptypes or "weather" in themes
    d["f_money"] = "money" in themes
    d["f_trust"] = "trust" in themes or bool(ptypes & {"promise_not_kept", "input_quality", "seed_quality"})
    d["f_delivery"] = "delivery" in ptypes
    d["f_stock"] = "stock" in ptypes or r["outcome"] == "no_sale_stock_gap"
    d["f_lost"] = r["outcome"] in ("lost_blocker", "no_sale_stock_gap")
    d["f_price_any"] = bool(PRICE_WORDS.search((r.get("summary") or "") + " " + (r.get("blocker") or "")))
    d["f_price"] = r["outcome"] == "objection_price" or any(s["theme"] in ("money", "market_price") and PRICE_WORDS.search(s["text"]) for s in r.get("stress", []))
    ld_text = lambda x: bool(re.search(r"lucky\s*draw|lucky-draw", x or "", re.I))
    if any(ld_text(x) for x in r.get("pitched", []) + r.get("offers", [])) and "Lucky draw offer" not in d["pitch_groups"]:
        d["pitch_groups"] = sorted(set(d["pitch_groups"]) | {"Lucky draw offer"})
    if any(ld_text(a_.get("product", "") + " " + a_.get("note", "")) for a_ in r.get("asked", [])) and "Lucky draw offer" not in d["ask_groups"]:
        d["ask_groups"] = sorted(set(d["ask_groups"]) | {"Lucky draw offer"})
    d["f_ld"] = "Lucky draw offer" in d["pitch_groups"]
    d["f_sold"] = r["outcome"] == "sold_in_call"
    d["f_sale_or_order"] = d["f_sold"] or d["has_order"]
    d["f_comp"] = bool(COMP_WORDS.search(r.get("blocker") or "")) or any(COMP_WORDS.search(s["text"]) for s in r.get("stress", []))
    d["f_minorder"] = bool(MINORD.search(txt))
    d["f_callback"] = r["outcome"] in ("will_call_back", "undecided", "leaning_yes")
    out.append(d)
calls = out
for c in calls:
    c["call_key"] = f'{c["date"]}#{c["idx"]}'

TREND_METRICS = [
 ("f_water", "Not enough water or rain"), ("f_rain", "Rain damage or bad weather"), ("f_money", "Short of money"),
 ("f_trust", "Trust problem or failed product"), ("f_ld", "Agent pitched the lucky draw"), ("f_sale_or_order", "Sold on the call or order within a day"),
 ("f_lost", "Sale lost to delivery, stock or credit"), ("f_price", "Price was a reason for not buying"),
]
TREND_CROPS = ["Wheat", "Mustard", "Paddy (rice)", "Cotton"]
days = []
for date in sorted({c["date"] for c in calls}):
    real = [c for c in calls if c["date"] == date and c["is_real"]]
    n = len(real)
    row = {"date": date, "n": n, "n_all": sum(c["date"] == date for c in calls), "m": {}, "crops": {}}
    for k, _ in TREND_METRICS:
        v = sum(c[k] for c in real); lo, hi = wilson(v, n)
        row["m"][k] = {"k": v, "p": v / n if n else 0, "lo": lo, "hi": hi}
    for cr in TREND_CROPS:
        v = sum(cr in c["crop_names"] for c in real); lo, hi = wilson(v, n)
        row["crops"][cr] = {"k": v, "p": v / n if n else 0, "lo": lo, "hi": hi}
    days.append(row)


# --- all-calls layer: Genesys disposition fields for EVERY farmer call that day (no sampling, no reading) ---
def disp_layer():
    path = os.path.join(HERE, "..", "output", "month_calls.jsonl")
    if not os.path.exists(path): return None
    def toks(v):
        o = []
        for t in (v or "").split(","):
            t = t.strip().lower()
            if t and t not in ("not discussed", "not dicussed", "none", "null", "n/a", "not mentioned"): o.append(t)
        return list(dict.fromkeys(o))
    by = C.defaultdict(list)
    for l in open(path):
        r = json.loads(l); by[r["call_start"][:10]].append(r)
    CROPS = ["wheat", "mustard", "paddy", "cotton", "gram", "onion", "maize", "soyabean", "groundnut"]
    days = []; crop_tot = C.Counter(); prod_tot = C.Counter(); l2_tot = C.Counter(); prod_day = {}
    for day, cs in sorted(by.items()):
        n = len(cs); row = {"date": day, "n": n}
        def share(f): k = sum(1 for c in cs if f(c)); lo, hi = wilson(k, n); return {"k": k, "p": k / n, "lo": lo, "hi": hi}
        row["out"] = share(lambda c: c["direction"] == "OUTBOUND")
        for nm, v in (("hot", "Hot"), ("warm", "Warm"), ("cold", "Cold")): row[nm] = share(lambda c, v=v: c["d_lead"] == v)
        row["price"] = share(lambda c: (c["d_price"] or "").lower() == "yes")
        row["lucky"] = share(lambda c: "lucky" in (c["d_offer"] or "").lower() or "draw" in (c["d_offer"] or "").lower())
        row["water"] = share(lambda c: "water" in (c["d_issue"] or "").lower())
        row["pest"] = share(lambda c: any(w in (c["d_issue"] or "").lower() for w in ("pest", "aphid", "worm", "thrip", "whitefl", "larva", "stem fly")))
        row["nitrogen"] = share(lambda c: "nitrogen" in (c["d_issue"] or "").lower())
        row["crops"] = {cr: sum(1 for c in cs if cr in toks(c["d_crop"])) for cr in CROPS}
        pd = C.Counter(t for c in cs for t in toks(c["d_product"]))
        prod_day[day] = pd; prod_tot.update(pd)
        for c in cs: crop_tot.update(toks(c["d_crop"])); l2_tot[c["d_l2"]] += 1
        days.append(row)
    allc = [c for cs in by.values() for c in cs]
    def price_by(keyfn, minn, top):
        agg = C.defaultdict(lambda: [0, 0])
        for c in allc:
            y = (c["d_price"] or "").lower() == "yes"
            for k in set(keyfn(c)): agg[k][0] += 1; agg[k][1] += y
        return sorted([[k, v[0], v[1]] for k, v in agg.items() if v[0] >= minn], key=lambda x: -x[1])[:top]
    price = {"all": [len(allc), sum(1 for c in allc if (c["d_price"] or "").lower() == "yes")],
             "product": price_by(lambda c: toks(c["d_product"]), 300, 25), "crop": price_by(lambda c: toks(c["d_crop"]), 300, 15),
             "offer": [["Lucky draw discussed", *price_by(lambda c: ["x"] if any(w in (c["d_offer"] or "").lower() for w in ("lucky", "draw")) else [], 1, 1)[0][1:]],
                       ["Lucky draw not discussed", *price_by(lambda c: ["x"] if not any(w in (c["d_offer"] or "").lower() for w in ("lucky", "draw")) else [], 1, 1)[0][1:]]],
             "calltype": price_by(lambda c: [c["d_l2"]], 300, 10), "lead": price_by(lambda c: [c["d_lead"]], 300, 3)}
    top = [p for p, _ in prod_tot.most_common(8)]
    for row in days: row["products"] = {p: prod_day[row["date"]][p] for p in top}
    return {"days": days, "crops": CROPS, "top_crops": crop_tot.most_common(15), "top_products": prod_tot.most_common(20), "top_prod_names": top,
            "l2": l2_tot.most_common(10), "total": sum(d["n"] for d in days), "price": price}

# --- how far the call tags agree with Claude's reads (same calls, both sources) ---
def trust_layer(calls):
    path = os.path.join(HERE, "..", "output", "month_calls.jsonl")
    if not os.path.exists(path): return None
    need = {c["call_id"] for c in calls if c.get("call_id")}
    disp = {}
    for l in open(path):
        r = json.loads(l)
        if r["call_id"] in need: disp[r["call_id"]] = r
    nd = lambda v: (v or "").strip().lower() in ("", "not discussed", "not dicussed", "none", "n/a")
    low = lambda v: (v or "").lower()
    real = [c for c in calls if c["is_real"] and c["call_id"] in disp]
    out = {"n": len(real), "crops": [], "flags": [], "lead": {}}
    for cr, key in [("Wheat", "wheat"), ("Mustard", "mustard"), ("Paddy (rice)", "paddy"), ("Cotton", "cotton"), ("Gram (chickpea)", "gram"), ("Onion", "onion"), ("Maize", "maize")]:
        mine = [c for c in real if cr in c["crop_names"]]
        hit = sum(1 for c in mine if key in low(disp[c["call_id"]]["d_crop"]))
        blank = sum(1 for c in mine if nd(disp[c["call_id"]]["d_crop"]))
        extra = sum(1 for c in real if cr not in c["crop_names"] and key in low(disp[c["call_id"]]["d_crop"]))
        out["crops"].append({"crop": cr, "read": len(mine), "tag_agrees": hit, "tag_blank": blank, "tag_only": extra})
    def flag(name, mine_f, tag_f):
        a = [c for c in real if mine_f(c)]; b = [c for c in real if tag_f(disp[c["call_id"]])]
        both = sum(1 for c in a if tag_f(disp[c["call_id"]]))
        out["flags"].append({"name": name, "read": len(a), "tag": len(b), "both": both})
    flag("Water stress", lambda c: c["f_water"], lambda d: "water" in low(d["d_issue"]))
    flag("Lucky draw pitched", lambda c: c["f_ld"], lambda d: "lucky" in low(d["d_offer"]) or "draw" in low(d["d_offer"]))
    flag("Pricing concern", lambda c: c["f_price"], lambda d: low(d["d_price"]) == "yes")
    flag("Any product pitched", lambda c: bool(c["pitch_items"]), lambda d: not nd(d["d_product"]))
    for b in ["Sold on the call", "Interested, no order yet", "Will decide or call back", "Price held them back", "Lost to delivery, stock or credit", "Not interested now", "Advice or follow-up, no sale pitched", "Complaint left open"]:
        cs = [c for c in real if c["bucket"] == b]
        out["lead"][b] = {"n": len(cs), **{k: sum(1 for c in cs if disp[c["call_id"]]["d_lead"] == k) for k in ("Hot", "Warm", "Cold")}}
    tag_ids = {c["call_id"] for c in real if low(disp[c["call_id"]]["d_price"]) == "yes"}
    ty = [c for c in real if c["call_id"] in tag_ids]; tn = [c for c in real if c["call_id"] not in tag_ids]
    out["price"] = {"tag_yes": len(ty), "tag_yes_main": sum(c["bucket"] == "Price held them back" for c in ty), "tag_yes_reason": sum(c["f_price"] for c in ty),
                    "tag_yes_sold": sum(c["f_sold"] for c in ty), "tag_no": len(tn), "tag_no_sold": sum(c["f_sold"] for c in tn)}
    return out

def audit_load():
    f = os.path.join(HERE, "..", "output", "audit_check.json")
    return json.load(open(f)) if os.path.exists(f) else None

# --- focused price reads (quoted price vs what the farmer expected): one record per call, read by Claude from the transcript ---
def price_layer():
    import glob
    fs = sorted(glob.glob(os.path.join(HERE, "..", "output", "price_reads", "price_*.jsonl")))
    if not fs: return None
    recs = []
    for f in fs:
        for l in open(f):
            r = json.loads(l)
            for it in r.get("items", []):
                hit = [h for h in CM.item_for(it["product"]) if "deposit" not in (h.get("group") or "").lower()]
                it["name"] = disp_name(hit[0]["name"]) if hit else None
                it["family"] = hit[0]["family"] if hit else ("Offer, gift or payment term" if CM.is_offer(it["product"]) else None)
            recs.append(r)
    return recs

D = {"label": label, "price_reads": price_layer(), "price_review": json.load(open(os.path.join(HERE, "..", "price_pair_review.json"))) if os.path.exists(os.path.join(HERE, "..", "price_pair_review.json")) else [], "audit": audit_load(), "disp": disp_layer(), "trust": trust_layer(calls), "calls": calls, "days": days,
     "trend_metrics": TREND_METRICS, "trend_crops": TREND_CROPS,
     "groups": [g for g, _ in GROUPS], "stage_order": STAGE_ORDER, "n_all": len(calls)}
html = open(os.path.join(HERE, "..", "dashboard", "template.html"), encoding="utf-8").read()
out_path = os.path.join(HERE, "..", "dashboard", "farmer_voice_dashboard.html")
open(out_path, "w", encoding="utf-8").write(html.replace("/*DATA*/null", json.dumps(D, ensure_ascii=False, default=str)))
print("wrote", out_path, len(calls), "calls,", len(days), "day(s)")
