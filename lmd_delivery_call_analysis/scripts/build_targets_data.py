"""
Builds output/lmd_targets_data.json: indicative targets (baseline -> realistic -> stretch) for the Goals tab.

Two levers, combined as (1 - sales effect) x (1 - partner effect):
 SALES   weak farmer intent on the sales call (from the 599 reads, reweighted to the real order mix from
         sobol_sample_600.json pools). Realistic: coaching catches 30-50% of weak-intent orders; stretch: 50%.
         Effect is scaled by the share of orders that have a sales call (COVER).
 PARTNER per-partner hold / return / pickup rates (hold_baseline_packages.json). Realistic: partners worse than
         the 75th-percentile partner are brought to it. Stretch: worse than the median partner brought to the median.
Correlational estimate, not a controlled test. Usage: /usr/bin/python3 scripts/build_targets_data.py
"""
import collections
import datetime as dt
import json
import os
import statistics as st

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "output")
COVER = 0.71          # share of orders that have a sales call (CLAUDE.md, 2026-10-01 match)
CATCH_LO, CATCH_HI = 0.3, 0.5
P = dt.datetime.fromisoformat


def load(n):
    with open(os.path.join(OUT, n), encoding="utf-8") as f:
        return json.load(f)


def seg_of(c):
    return "FC" if c.startswith("SI") else "DVS" if c.startswith("STORE") else None


def hrs(r, a, b):
    if r[a] and r[b] and P(r[b]) > P(r[a]):
        return (P(r[b]) - P(r[a])).total_seconds() / 3600


def main():
    pools = load("sobol_sample_600.json")["pools"]
    reads = load("lmd_sales_reads_data.json")["reads"]
    pk = load("hold_baseline_packages.json")
    fr = {r["package_id"]: r["to_franchise_id"] for r in load("hold_baseline_partners.json")}
    goals_k = {s: d["kpi"] for s, d in load("lmd_goals_data.json")["seg"].items()}
    res = {"cover": COVER, "catch": [CATCH_LO, CATCH_HI], "seg": {}}

    for seg in ("FC", "DVS"):
        N = {sl: pools[f"{seg}/{sl}"] for sl in ("clean", "held", "returned")}
        tot = sum(N.values())
        rs = [r for r in reads if r["seg"] == seg]
        wk = {sl: sum(1 for r in rs if r["slice"] == sl and r["intent"] == "weak") / sum(1 for r in rs if r["slice"] == sl) for sl in N}
        W = {sl: N[sl] * wk[sl] for sl in N}
        Wt = sum(W.values())
        share = Wt / tot
        ret_w, ret_n = W["returned"] / Wt, (N["returned"] - W["returned"]) / (tot - Wt)
        hold_w, hold_n = W["held"] / Wt, (N["held"] - W["held"]) / (tot - Wt)

        def sales_rel(f, kind):
            if kind == "ret":
                return COVER * f * share * (ret_w - ret_n) / (N["returned"] / tot)
            return COVER * f * share * (hold_w - hold_n) / (N["held"] / tot)

        # partner-level
        rows = [r for r in pk if seg_of(r["package_id"]) == seg]
        a = collections.defaultdict(lambda: {"n": 0, "picked": 0, "held": 0, "ret": 0, "pick": []})
        for r in rows:
            x = a[fr.get(r["package_id"])]
            x["n"] += 1
            x["ret"] += r["return_events"] > 0
            if r["t_verified"]:
                x["picked"] += 1
                x["held"] += r["holds_post_pickup"] > 0
            h = hrs(r, "t_in_transit", "t_verified")
            if h is not None:
                x["pick"].append(h)
        tn = sum(v["n"] for v in a.values()); tp = sum(v["picked"] for v in a.values())
        hold_rate = {k: v["held"] / v["picked"] for k, v in a.items() if v["n"] >= 30 and v["picked"] >= 20}
        ret_rate = {k: v["ret"] / v["n"] for k, v in a.items() if v["n"] >= 30}
        pick_med = {k: st.median(v["pick"]) for k, v in a.items() if v["n"] >= 30 and len(v["pick"]) >= 30}
        q = lambda d, p: sorted(d.values())[int(p * len(d))]

        def partner_hold(p):
            t = q(hold_rate, p)
            new = sum((v["held"] if (k not in hold_rate or hold_rate[k] <= t) else t * v["picked"]) for k, v in a.items())
            return 1 - new / sum(v["held"] for v in a.values())

        def partner_ret(p):
            t = q(ret_rate, p)
            new = sum((v["ret"] if (k not in ret_rate or ret_rate[k] <= t) else t * v["n"]) for k, v in a.items())
            return 1 - new / sum(v["ret"] for v in a.values())

        allp = [h for v in a.values() for h in v["pick"]]
        pm0 = st.median(allp)

        def partner_pick(p):
            t = q(pick_med, p)
            new = []
            for k, v in a.items():
                new += [h * t / pick_med[k] for h in v["pick"]] if (k in pick_med and pick_med[k] > t) else v["pick"]
            return st.median(new)

        K = goals_k[seg]
        out = []

        def add(key, label, base, kind, lever):
            if kind in ("ret", "hold"):
                comb = lambda f, pr: base * (1 - sales_rel(f, kind)) * (1 - pr)
                pr_r = partner_ret(0.75) if kind == "ret" else partner_hold(0.75)
                pr_s = partner_ret(0.5) if kind == "ret" else partner_hold(0.5)
                out.append({"key": key, "label": label, "unit": "%", "base": base, "real_lo": round(comb(CATCH_HI, pr_r), 1), "real_hi": round(comb(CATCH_LO, pr_r), 1),
                            "stretch": round(comb(CATCH_HI, pr_s), 1), "lever": lever})

        add("ret_end", "Ended returned", K["returned"], "ret", "Sales + partners")
        add("ret_act", "Return activity", K["ret_activity"], "ret", "Sales + partners")
        add("post_hold", "Held after pickup", K["post_hold"], "hold", "Mostly partners (Sales moves it only a little)")
        out.append({"key": "pick_med", "label": "Pickup time, median", "unit": "h", "base": K["pick_med"], "real_lo": round(partner_pick(0.75)),
                    "real_hi": round(partner_pick(0.75)), "stretch": round(partner_pick(0.5)), "lever": "Partners only"})
        res["seg"][seg] = {
            "weak_share": round(100 * share, 1), "ret_weak": round(100 * ret_w, 1), "ret_other": round(100 * ret_n, 1),
            "hold_weak": round(100 * hold_w, 1), "hold_other": round(100 * hold_n, 1),
            "sales_rel_ret": [round(100 * sales_rel(CATCH_LO, "ret"), 1), round(100 * sales_rel(CATCH_HI, "ret"), 1)],
            "sales_rel_hold": [round(100 * sales_rel(CATCH_LO, "hold"), 1), round(100 * sales_rel(CATCH_HI, "hold"), 1)],
            "partners_considered": len(hold_rate), "partners_lifted_p75_hold": sum(1 for k in hold_rate if hold_rate[k] > q(hold_rate, .75)),
            "partners_lifted_med_hold": sum(1 for k in hold_rate if hold_rate[k] > q(hold_rate, .5)),
            "hold_p75": round(100 * q(hold_rate, .75), 1), "hold_med": round(100 * q(hold_rate, .5), 1),
            "orders_with_call": tot, "rows": out,
        }
        print(seg, json.dumps(res["seg"][seg]["rows"]))
    with open(os.path.join(OUT, "lmd_targets_data.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, separators=(",", ":"))


if __name__ == "__main__":
    main()
