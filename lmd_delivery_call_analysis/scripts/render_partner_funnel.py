"""
Splice output/partner_funnel/partner_funnel_data.json into dashboard/partner_funnel_template.html
-> dashboard/lmd_partner_funnel.html (gitignored: partner names + call summaries).
Edit the template, not the rendered file. Open the rendered file directly in a browser.
Usage: python3 scripts/render_partner_funnel.py
"""
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = json.load(open(os.path.join(BASE, "output", "partner_funnel", "partner_funnel_data.json"), encoding="utf-8"))
saved_p = os.path.join(BASE, "output", "saved_orders", "saved_orders.json")   # build_saved_orders.py
if os.path.exists(saved_p):
    data["saved"] = json.load(open(saved_p, encoding="utf-8"))
tpl = open(os.path.join(BASE, "dashboard", "partner_funnel_template.html"), encoding="utf-8").read()
blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
out = os.path.join(BASE, "dashboard", "lmd_partner_funnel.html")
open(out, "w", encoding="utf-8").write(tpl.replace("/*__DATA__*/null", blob))
print(f"Wrote {out} ({os.path.getsize(out) / 1e6:.1f} MB)")
