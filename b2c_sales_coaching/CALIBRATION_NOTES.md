# B2C sales coaching: calibration round 1 (2026-10-06)

20 MH call-centre orders (CSRMH/APPMH, first in_transit 1-4 Oct, deterministic sample), prompt `prompts/coach_prompt_v1.md`.
Reads: `output/reads_calib.jsonl` (gitignored, PII). Fetch: `scripts/fetch_cohort.py`; view: `scripts/show_call.py`; save+check: `scripts/save_read.py`.
Cohort match rate in the 40-order sample: 32 matched, 1 probable, 7 no call (80% clean).

## Result
7 of 20 calls carry a flag (10 flags after the 'shanbhar takke' correction). pushed_past_objection x4, exaggerated_claim x2, cancel_later x1, earlier_order_ignored x1,
booked_despite_ask_family x1, verification_call_scripted x1 (new code). Positives: honest_timeline 13, delivery_logistics 12,
need_established 10, farmer_led_quantity 9, payment_explained 6, objection_answered 4.

## Prompt changes proposed (not yet applied; need user decisions)
1. New flag `verification_call_scripted` (call 7482655526, HIGH). Agent tells farmer what to say on the confirmation call so an unpaid advance does not block the order. Suspected again in 7472955977 (audio check needed).
2. Severity rule for AGREED_AFTER_PUSH: v1 says LOW always; real calls with 2+ rounds of pressure (7469241776, 7478061104, 7478466636) were set NORMAL. Proposed: LOW = one push, NORMAL = 2+ pushes or trust/guilt pressure, HIGH = explicit "I don't want it" never retracted or a refusal-advice flag.
3. Decide how to label a pushed yes where a physical blocker stays (no water, no money): v1 forces MODERATE, reader thinks it is low intent.
4. New candidate flag `welcome_kit_not_mentioned`: bill carries a 100 rupee Agro+ Advance line in 8 of 20 bills; clearly explained in 2 of them (7433325474, 7482655526), unmentioned in the rest.
5. Candidate flag `return_discouraged` (7458860204: "naka karu return naka karu order"): decide whether this is pressure or good practice.
6. "shanbhar takke" (100 percent) is an ordinary reassurance idiom, NOT an exaggerated claim (user correction, 2026-10-06). exaggerated_claim fires only on a specific, checkable promise the agent cannot know: weather, shelf-life/validity guarantees, yield numbers, a result guarantee with a number. Call 7478402052 flag removed; 7469241776 (rain will fall) and 7478061104 (3-year guarantee) kept.
7. "not now then agreed" cases handled by Rule 2 correctly: 7473848301, 7479249093, 7478090144 (medium: father to be told).

## Learnings from the 599 LMD Sobol sales reads (checked 2026-10-06; MH subset n=161: 61 clean, 40 held, 60 returned)
Source: lmd_delivery_call_analysis/output/sobol_reads.jsonl + sobol_sample_600.json. Tag shares are crude keyword counts over Claude-written fields: directional only.
- Weak farmer intent (MH): clean 5%, held 33%, returned 42%. Many "weak" reads were exactly the pushed-yes cases (e.g. 7433312630: already sprayed, said decide later, agent kept selling a 4-product bundle, farmer finally said "chalel"). So v1's rule "AGREED_AFTER_PUSH is never weak" contradicts the evidence. Use a separate final_intent value WEAK_PUSHED (or WEAK) when a blocker stays unresolved.
- Outcome mapping differs by cue: "no cash now" tracks HOLD (MH 1% clean, 15% held, 3% returned); "wants to decide later / ask family / call back" tracks RETURN (14% clean, 12% held, 28% returned); agent-grown order 19/20/30.
- Did not separate (keep on the do-not-flag list): price haggling, wallet points / coupon / gift talk (about 50-55% in every group). Receiver not the farmer was flat (all states: clean 8/199, held 7/200, returned 11/200), so booked_despite_ask_family should carry low weight.
- New patterns seen in MH reads and not in v1: (1) farmer's need date earlier than the delivery date and agent books anyway (7419313413, 7425511763); (2) farmer says already sprayed / already has the product and agent keeps selling a bundle (7433312630, 7444453147, 7455030089, 7439909817); (3) offer-expiry urgency used against a stated deferral (7413398089, 7447729436); (4) farmer often away from home and last order returned for it (7439909817); (5) village closed for delivery, drop via a nearby village (7379470486, 7447729436); (6) earlier gift (torch battery) never arrived and agent sells again (7478858189); (7) order booked in the farmer's name for commission or another buyer (7452274110).
- Positives seen in clean/strong: farmer calls with a specific order and agrees at once (7465115015, 7465025598); agent explains the wallet credit / coupon used (7451369174); 7-day open-and-check with piece-for-piece replacement stated (7468443210).
- Structure: the Sobol schema had `agent_promised` and `delivery_promise`. v1 output lacks a structured promises list; add one (delivery date, price, gift, replacement) so promised vs actual TAT/outcome can be joined later.

## Applied to prompts/coach_prompt_v1.md (2026-10-06) — still DRAFT, not frozen
Done: WEAK_PUSHED intent; severity by push count (LOW one push, NORMAL 2+ or guilt pressure, HIGH explicit refusal/flag 13); `risk` tag (hold|return|both) on every flag; reassurance idioms never flagged; exaggerated_claim limited to specific checkable promises; flags 1/5/6/8 widened; new flags 13 verification_call_scripted (HIGH) and 14 order_in_name_for_other_buyer; flag 3 default LOW; promises[] list; positives replacement_window_explained and credit_or_coupon_explained; log-only list (welcome kit not explained, "do not return" advice).
Saver updated (scripts/save_read.py, --validate-all). The 20 calibration reads were patched to the new schema (risk added; calls 7469241776, 7478061104, 7478466636 set to WEAK_PUSHED); promises[] left empty (not backfilled). This was a rules re-application, NOT an independent re-read.
Still open: decisions on welcome-kit flag and "do not return" advice (log-only for now); agent->team-leader mapping; probable-match calls; held-out test on the 12 unread matched calls (indexes 20-31 in output/cohort_2026-10-01_2026-10-04.json) before freezing.

## Held-out test: 12 unread matched calls (indexes 20-31), prompt v1 + learnings (2026-10-06)
Result: 0 of 12 calls flagged (first 20: 7 of 20). Intent: 7 STRONG, 5 MODERATE, 0 weak. Avg positives 3.4 per call (first 20: 2.7). All 32 reads re-validated, 0 problems.
Positives most common: honest_timeline 9, delivery_logistics_confirmed 7, need_established_first 7, objection_answered 6, payment_explained 5, credit_or_coupon_explained 4.
Borderline calls left unflagged on purpose, for the user to rule on:
- 7450999418: ~9,800 rupee, 8-line order to a paddy farmer who first said nothing looks wrong and sprayed 4 days ago; he then asked the price and added an item himself. No delivery date or payment mode stated. Candidate rule: order-size vs stated-need.
- 7442775006: farmer asked 50 ml, final 2 x 500 ml plus 2 growth products (~3,350 rupees); he said "ho don pathava ha ho" but units are garbled.
- 7474414206: 1000 rupee minimum-order top-up; farmer accepted ("chalel ek power gel kara") and had himself asked for Power Gel.
- 7446525343: size steered 24 -> 32x28 (5006 rupees) after "5000 will not work"; farmer chose it himself.
- 7482240996: "shanbhar takke jatan" (will go for sure) to "will it go?" Treated as reassurance per the idiom rule.
- 7472959170: month-end vehicle urgency line and contradictory coupon statements; farmer gave a shop number and agreed.
- 7472470971: agent disclosed a 10-12 day stock gap against an 8-day need; farmer accepted.
New positive candidates: `no_upsell_when_not_needed` (7455530840: told farmer a fungicide is not needed), `delivery_partner_brought_in` (7482596668), `not_served_village_stated_plainly` (7464424437, 7472959170).
Possible reading of the 0/12: farmer-initiated calls are clean, OR the prompt is now too lenient. Needs user ruling on the borderline list, then a re-read of those 7.

## User rulings on delivery time (2026-10-06) — applied to prompt v1 (Rule 6, flags 15-17) and saver
1. Need earlier than the confirmed delivery date = flag `delivery_later_than_need`, even if the farmer accepts and even if the agent warned. Applied: 7472470971 (agent's own schedule needs Armda ~8 days after the spray; delivery around 10th-12th of next month).
2. Agent never states when the order will arrive = flag `delivery_date_not_stated`, non-negotiable. Applied (5): 7486648805, 7473749682, 7473740743, 7472955977 (POOR transcript, check audio), 7450999418 (garbled "chalate paryant yen order", check audio). Saver now rejects a confirmed order that has neither a delivery_date promise nor this flag; delivery_date promises were backfilled on the other 27 reads with exact quotes.
3. Farmer wants it later than the agent's stated date by more than 1-2 days = flag `delivery_earlier_than_farmer_wants`. No clear case found in the 32 reads.
Not flagged but possible, need the real dates (digits dropped by speech-to-text): 7443097774 (farmer plants in 1-3 days; agent said "Tuesday to Monday"; farmer said late is fine) and 7433325474 (farmer leaving home today; delivery "24th").
Severity default for flags 15-17 is NORMAL (HIGH only if the farmer says he will cancel or refuse).

## Waiver rule (user, 2026-10-06)
If the farmer explicitly says a later delivery is fine ("late is fine"), do NOT flag delivery_later_than_need. A bare "ok / thik ahe" after the agent gives the date is not a waiver. Consequences: 7443097774 stays unflagged (farmer said "ha late chalu tar chalate"); 7472470971 stays flagged (farmer only said "thik ahe karun" to the 10th-12th date, no explicit waiver).

## v1.1 audit (2026-10-07)
User concern: 52% of calls flagged vs an expected 5-10%. Audit: 60 random flagged calls (2 x 30) re-read in full, then every flag of the changed codes (delivery 15-17, exaggerated, points, order grew, hard-conduct codes) re-read: 224 calls.
Result of the first 30: 18 clearly right, 8 borderline, 4 wrong; of 75 flags in the 60 calls 14 were wrong, 4 mislabelled (delivery 16 vs 17), 11 calls lost every flag. Wrong flags came from: reassurance idioms read as claims ("shanbhar takke"), points talk the farmer led, additions the farmer accepted, delivery flags on cut-off, transferred or follow-up calls, and one flag using a dispatch date not in the call.
Applied: prompt v1.1 (Rule 7, tiers, narrower flags 4, 10, 12, 15-17); 38 flags dropped, 15 lowered to LOW, 7 relabelled, 9 calls set UNCLEAR, 4 delivery promises added (output/audit_v1_1_decisions.txt). Gold set checked: 2 flags dropped (garbled delivery), 0 added. v1.0 backups: reads_daily.v1_0_backup.jsonl, reads_calib.v1_0_backup.jsonl.
Rates after audit (491 calls, 1-3 Oct): Tier 1 conduct 12.8%, Tier 2 pressure 23.8%, Tier 3 delivery 19.6%, any flag 46.4%. Pushed-past-objection and missing delivery day are common, real behaviours; they stay visible but are not the headline.

## 2026-10-07 follow-up to v1.1 audit
- Pushed-only audit: all 49 pushed-only calls re-read. 7 of the first 30 and none-to-1 of the last 19 were wrong. Precision about 80%. Total drops after the audit: 45 flags (was 38), 15 severity changes, 7 relabels.
- Tier rates, 1-3 Oct, 491 calls: Tier 1 conduct 12.8% (63), Tier 2 pressure 22.4%, Tier 3 delivery 19.6%, any flag 45.0%.
- Tier 1 stays wide. Without order_grew_beyond_ask and booked_despite_ask_family it would be 10.6%. Kept because they are real conduct, and outcome sample (n=7, n=4) is too small to say otherwise.
- Agent ranking needs 10+ calls; fewer are shown as "too few to judge".
- Outcome join (1-3 Oct): flagged orders 8.6% return/cancel, 24.0% hold, but 52% still open (3-6 days old). NOT conclusive. RE-RUN `scripts/outcome_join.py` about 2026-10-28 (after 3+ weeks).

## 2026-10-07 pushed-only audit finished + fresh blind sample (5 Oct)
- Pushed-only audit complete: 49 calls re-read, 8 flags wrong (one more drop, 7472459841, from the last 19). Precision about 84%. Total drops after v1.1 audit: 46 flags.
- Blind sample: first 30 unread calls of 5 Oct (Monday), read under v1.1 with no look at earlier flags. 24 confirmed orders, 6 follow-up/cut-off/hello-only (Rule 7, UNCLEAR). Result: Tier 1 6/30 (20%), Tier 2 3/30 (10%), Tier 3 2/30 (6.7%), any flag 9/30 (30%).
- Versus 1-3 Oct audited: Tier 1 12.8%, Tier 2 22.2%, Tier 3 19.6%, any 44.8%. n=30 is small (Tier 1 95% range roughly 8-39%), so no firm conclusion. But two differences stand out: (1) exaggerated_claim NORMAL is 4/30 (13%) vs 4.9% before: all four are "khatri/guarantee" wording in the agent's pitch; (2) delivery_date_not_stated is 1/30 vs 15.3% and pushed_past_objection NORMAL 2/30 vs 16.7%.
- Possible reasons: one day vs three, a Monday mix, a stricter reading in the audit than in a fresh read, or the audit dropped flags that a first read would have kept. Needs the full 5 Oct day (201 readable calls, 30 read) to settle.
- Same reader wrote the audit and this sample, so this is not an independent check.

## 2026-10-07 full 5 Oct read (201 calls) under frozen v1.1
- All 201 readable calls (matched + transcript) read one by one. Not read: 24 probable matches, 207 orders with no call, matched calls with no transcript. 160 confirmed orders, 41 UNCLEAR (follow-up, verification, cut or broken recordings).
- Rates, 5 Oct (n=201): Tier 1 conduct 17.4% (35), Tier 2 pressure 17.4% (35), Tier 3 delivery 14.4% (29), any flag 39.8% (80). 1-3 Oct audited (n=491): 12.8 / 22.2 / 19.6 / 44.8.
- Top flags 5 Oct: exaggerated_claim 32, pushed_past_objection 25, delivery_date_not_stated 24, booked_despite_no_cash 10, earlier_order_ignored 7.
- Reading: the 30-call blind sample (20/10/6.7) was a bit off in both directions. The full day is closer to 1-3 Oct, but Tier 1 is higher (17.4 vs 12.8) because exaggerated_claim is 32 calls (about 16%) vs about 8% before. Almost all are "khatri / shanbhar takke result / guarantee" wording. This is the rule to review next; the user decides if "guarantee" in the pitch is conduct or pitch style.
- Any-flag rate is still about 40%, not 5-10%. No sign the first read was inflated; the audit already cut the earlier 52% to 45%. A 5-10% rate would only come from a much narrower definition.
- Same reader for audit, blind sample and full day; no independent check yet. Audio not checked.

## 2026-10-07 probable matches, 5 Oct (24 orders)
- 10 of the 24 had no transcript (calls 2-20 s long, hello-only). Not read. The other 14 read under v1.1.
- Most are not the sales call: payment/screenshot follow-ups, wrong person, holiday, "will call later" (9 UNCLEAR). 4 look like the order call and were kept (gap 38-343 min). 1 post-order upsell that did not sell. 
- Flags: pushed_past_objection x3, delivery_date_not_stated x1. These 14 calls are added to the 5 Oct dashboard counts (215 read vs 201 matched).
- Dashboard window now 1-5 Oct (render_dashboard.py --from 2026-10-01 --to 2026-10-05); days with under 10 reads are hidden (4 Oct stub).
