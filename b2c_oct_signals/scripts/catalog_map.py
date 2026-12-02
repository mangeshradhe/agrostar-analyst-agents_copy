"""Map the product words Claude wrote on each call to the real catalog (item_mst).
Longest catalog-name match wins; unmatched labels are listed for review, never guessed."""
import json, re, os, collections as C
HERE = os.path.dirname(os.path.abspath(__file__))
CAT = json.load(open(os.path.join(HERE, "..", "output", "item_catalog_slim.json")))
JUNK_GROUPS = {"", "PKG", "MKT", "OTHER", "COMBO", "KIT", "FREEBIES", "OTHER HW", "COMBO HW", "SPARE PARTS", "WHITE JET"}
def base(n):
    n = re.sub(r"\(.*?\)", " ", n or "")
    n = re.sub(r"\b\d+(\.\d+)?\s*(x|\*)\s*\d+(\.\d+)?\b.*$", " ", n, flags=re.I)
    n = re.sub(r"\b\d+(\.\d+)?\s*(kg|gm|g|ml|l|ltr|litre|liter|pcs?|nos?|unit|ft)\b.*$", " ", n, flags=re.I)
    n = re.sub(r"\b(jar|drum|pouch|bucket|bag|pack|packet|combo|kit|offer|2022|2023|2024|2025|2026)\b.*$", " ", n, flags=re.I)
    return re.sub(r"\s+", " ", n).strip()
# one entry per base product: take the most common groups across its SKUs
by = C.defaultdict(list)
for r in CAT:
    b = base(r["name"])
    if b and r["product_group"] not in ("PKG", "MKT", "FREEBIES") and (r["sub_sub_product_group"] or "") not in JUNK_GROUPS - {""}:
        by[b.lower()].append(r)
PROD = {}
for b, rows in by.items():
    top = lambda k: C.Counter(x[k] for x in rows if x[k]).most_common(1)
    PROD[b] = {"name": rows[0]["name"].split("(")[0].strip() if False else b.title(),
               "product_group": (top("product_group") or [("",)])[0][0], "sub_product_group": (top("sub_product_group") or [("",)])[0][0],
               "sub_sub_product_group": (top("sub_sub_product_group") or [("",)])[0][0], "item_label": (top("item_label") or [("",)])[0][0], "skus": len(rows)}
# aliases: spellings and words farmers/agents use -> catalog base product (checked against PROD below)
ALIAS = {
 "stellar": "stelar", "rx 505": "arex 505", "arex": "arex 505", "sulfur": "sulphur maxx", "sulphur": "sulphur maxx", "power gel": "power gel",
 "commando": "commando", "kasper": "agrostar kasper hy. mustard", "sprayStar": "spraystar", "spraystar": "spraystar",
 "nutripro": "nutripro", "nutri pro": "nutripro", "sanchar": "sanchaar", "rostam": "roztam", "rustam": "roztam", "roztam": "roztam", "rapigen": "rapigen",
 "amaze-x": "amaze-x", "amaze x": "amaze-x", "mandoz": "mandoz", "florence": "florence", "tmt 70": "tmt 70", "humic power": "humic power nx",
 "agronil": "agronil gr", "wetsil": "wetsil plus", "cruiser": "cruzer plus", "cruzer": "cruzer plus", "faster": "faster", "bhumika": "bhumika",
 "tarpaulin": "tarplus", "tarplus": "tarplus", "triple motor": "spraystar triple motor", "triple-motor": "spraystar triple motor", "three-motor": "spraystar triple motor", "double-motor": "gladiator", "gladiator": "gladiator",
 "3221 wheat": "agrostar 3221 wheat", "wheat 3221": "agrostar 3221 wheat", "wheat 3224": "agrostar 3224 wheat", "wheat 3227": "agrostar 3227 wheat", "wheat 3222": "agrostar 3222 wheat", "wheat 3225": "agrostar 3225 wheat", "3225": "agrostar 3225 wheat", "3227": "agrostar 3227 wheat", "3224": "agrostar 3224 wheat", "3222": "agrostar 3222 wheat", "3221": "agrostar 3221 wheat",
 "regent": "bayer regent", "corajan": "coragen", "coragen": "coragen", "daisy": "daisy", "randhir": "randhir", "ranadhir": "randhir",
}
EXACT = {"agrostar 3221 wheat", "agrostar 3225 wheat", "agrostar 3227 wheat", "agrostar 3224 wheat", "agrostar 3222 wheat", "agrostar kasper hy. mustard"}
def lookup(key):
    k = key.lower()
    if k in PROD: return PROD[k]
    k2 = k.replace(" seeds", "")
    if k2 in PROD: return PROD[k2]
    hits = [v for b, v in PROD.items() if b == k or b.startswith(k + " ") or b.startswith(k)]
    return max(hits, key=lambda v: v["skus"]) if hits else None
TERMS = []
for a, tgt in ALIAS.items():
    v = lookup(tgt)
    if v: TERMS.append((a.lower(), v))
# catalog's own base names (only specific ones: >=5 letters, not a bare crop word)
GENERIC = {"agrostar", "battery", "drenching", "gibberellic acid", "silikon", "sugarcane special", "watermelon", "wheat", "mustard", "torch", "tomato", "onion", "maize", "cotton", "paddy", "chilli", "okra", "potato", "gram", "cumin", "pump", "kit", "bag", "seed", "seeds", "organic", "tarpaulin", "sprayer", "spray"}
for b, v in PROD.items():
    if len(b) >= 5 and b not in GENERIC and not re.fullmatch(r"[\d\W]+", b): TERMS.append((b, v))
TERMS.sort(key=lambda t: -len(t[0]))
SEEDWORD = [  # generic seed asks -> catalog crop groups (sub_product_group level only)
 ("wheat seed", "WHEAT"), ("mustard seed", "MUSTARD"), ("cumin seed", "CUMIN"), ("gram seed", "CHICKPEA"), ("pea seed", "PEA"), ("onion seed", "ONION"),
 ("maize seed", "MAIZE"), ("okra seed", "OKRA"), ("coriander seed", "CORIANDER"), ("sunflower seed", "SUNFLOWER"), ("potato seed", "POTATO"), ("chilli seed", "CHILLI"),
 ("watermelon seed", "WATERMELON"), ("cauliflower seed", "CAULIFLOWER"), ("tomato seed", "TOMATO"), ("lentil seed", "LENTIL"), ("spinach seed", "SPINACH"), ("mustard", "MUSTARD"), ("wheat", "WHEAT"), ("cumin", "CUMIN"),
]
def match(label):
    """returns list of catalog dicts found in the label (non-overlapping, longest first)"""
    l = " " + re.sub(r"[^a-z0-9.\-\s]", " ", label.lower()) + " "
    out = []; used = []
    for t, v in TERMS:
        i = l.find(t if t[0].isdigit() else " " + t)
        if i >= 0 and not any(a <= i < b for a, b in used):
            used.append((i, i + len(t) + 1)); out.append(v)
    return out
SEED_PG = {"FIELD CROP", "SEEDS", "VEG SEEDS", "VEGETABLES", "WHEAT", "PADDY", "COTTON", "MH MAIZE", "MAIZE", "SOYBEAN", "MUSTARD", "CUMIN"}
def family(v):
    pg, sp, ss = v["product_group"], v["sub_product_group"], v["sub_sub_product_group"]
    n = v["name"].lower()
    if ss == "TARPAULIN" or "tarplus" in n: return "Tarpaulin"
    if pg in ("PRE TORCH", "ECO TORCH") or "torch" in n: return "Torch"
    if pg in ("KNAPSACK S", "PSP", "B PUMP", "HW") or "sprayer" in n or "gladiator" in n: return "Sprayer and hardware"
    if pg in SEED_PG or "seed" in n or "wheat" in n or "mustard" in n: return "Seed"
    if pg in ("INSECTICID", "CP") : return "Insecticide"
    if pg == "FUNGICIDE": return "Fungicide"
    if "HUMIC" in sp or pg == "O MANURE" or ss in ("SULPHUR MAXX", "NUTRIPRO") or pg in ("WSF",): return "Fertiliser, manure and nutrients"
    if pg in ("BIOSTIMULA", "CN", "PGR", "ADJUVANT"): return "Growth boosters and plant tonics"
    return "Other catalog product"
import re as _re
def _override(it):
    n = it["name"].lower()
    m = _re.search(r"(?:agrostar )?(\d{4}) wheat", n) or _re.search(r"wheat (\d{4})", n)
    if m: return {"name": f"Agrostar {m.group(1)} Wheat Seeds", "family": "Seed", "group": "RESEARCH WHEAT" if m.group(1) != "3221" else "WHEAT", "what": "WHEAT", "pl": "PL"}
    if "coragen" in n: return {"name": "Coragen", "family": "Insecticide", "group": "CORAGEN", "what": "", "pl": ""}
    return it
def item_for(label):
    """-> list of {name, family, group, what} for one free-text label; seed words fall back to a crop-level seed line"""
    out = []
    for v in match(label):
        if v["name"] == "Wheat 3225" or v["name"].lower() == "agrostar 3225 wheat":
            out.append({"name": "Agrostar 3225 Wheat Seeds", "family": "Seed", "group": "RESEARCH WHEAT", "what": "WHEAT", "pl": "PL"}); continue
        out.append({"name": v["name"], "family": family(v), "group": v["sub_sub_product_group"], "what": v["sub_product_group"], "pl": v["item_label"]})
    if not out:
        g = seed_group(label)
        if g: out.append({"name": g.capitalize() + " seed (variety not named)", "family": "Seed", "group": g, "what": g, "pl": ""})
    return [_override(i) for i in out]
OFFER = re.compile(r"lucky draw|coupon|cashback|commission|referral|refer |joining|joined|adding .*farmer|bring(ing)? .*farmer|points|quiz|scheme|discount|pay on delivery|payment|delivery|gift|free |welcome|off\b|scheme|samriddhi|sachet|combo offer|booking|offer", re.I)
def is_offer(label): return bool(OFFER.search(label)) and not match(label)
def seed_group(label):
    l = label.lower()
    for k, g in SEEDWORD:
        if k in l: return g
    return None
if __name__ == "__main__":
    import sys
    R = [json.loads(x) for x in open(os.path.join(HERE, "..", "output", "reads_2026-10-14.jsonl"))]
    labs = C.Counter(); un = C.Counter(); hit = C.Counter()
    for r in R:
        if r["kind"] == "b2b_dealer": continue
        for p in r["pitched"]:
            m = match(p); labs["pitched"] += 1
            if m: hit["pitched"] += 1; [hit.update({v["name"] + " | " + v["sub_sub_product_group"]: 1}) for v in m]
            elif not seed_group(p): un[p] += 1
    print("pitched labels", labs, "matched", hit["pitched"]); print(hit.most_common(40)); print("UNMATCHED", len(un)); print(un.most_common(60))
