# 05 — LMD partner funnel, October 2026

Built 2026-11-17. Question (user): categorise each LMD partner from what they did on their orders
(app actions) and what the farmer said on the audited calls. Saathi-partner calls set aside.

Dashboard: `dashboard/lmd_partner_funnel.html` (local, gitignored — partner names + call summaries).
Scripts: `extract_partner_funnel.py` (BQ, ~7 GB) → `fetch_recording_times.py` (S3 HEAD) →
`build_partner_funnel.py` → `render_partner_funnel.py`. Data in `output/partner_funnel/` (gitignored).

## Scope and joins

- Orders whose package was first `in_transit` (dispatched to partner) 1–31 Oct. **DVS = order_type
  `STORE-ORDER` or a `STORE_` package** (297 CI packages are STORE-ORDER → DVS; user, 2026-11-17).
  FC = `SI` package that isn't a store order. UI/B2B, COCO CI, RP/RR left out.
- Partner = `to_franchise_id`. Only 1 of ~35k orders was split across partners.
- Partner actions = status-history rows with `platform = 'APP'`. FC has no `cancellation_requested`;
  partners use `return_requested` there. Hold/cancel/return `reason` UUIDs all decode via
  `delivery_localisedstring` (English rows).
- **Audit ↔ call log link:** no shared id. Same package + total `duration` within 2 s of the audit's
  `meta_data_call_duration` (HH:MM:SS) links 96% of Oct audits. Unlinked (mostly Nov) → S3 recording
  Last-Modified − 3.3 min; checked on 200 linked calls: 186 within 5 min.
- Call log `intelliphone_calls_insights` now runs to 1 Nov 01:15 (it was back-filled; it lands in batches).
  Phone numbers in it are masked (hex text, not real numbers) — can't be matched to people.
- 95% of connected log calls (to 30 Oct) have an audit, so an audit is a good stand-in for "they talked".

## Headline numbers

| | FC | DVS |
|---|---:|---:|
| Orders dispatched | 19,127 | 15,997 |
| Partners | 400 | 376 |
| Partner called the farmer | 71.0% | 79.3% |
| Call connected | 68.0% | 76.5% |
| Farmer gave a clear answer (audited) | 57.5% | 67.9% |
| Delivered (fully or partly) | 70.5% | 60.8% |
| Returned / cancelled | 27.0% | 37.3% |
| Cancel/return requests | 6,067 | 4,278 |
| … backed by the farmer on a call | 26.5% | 26.6% |
| … against the call | 10.4% | 12.3% |
| … no dial at all | 1.8% | 1.6% |
| Holds after the farmer said "deliver now" | 1,490 | 1,046 |
| "Not contactable" holds after a real answer | 753 | 482 |

- FC: 5,544 orders (29%) had no call we can see, yet 88.5% of them were delivered. Partners often
  deliver without calling through the platform.
- Partner groups (≥30 orders; first rule that fits): FC — Mismatch risk 16, Low effort 43, Below
  peers 29, On track 83, Strong 72. DVS — 21 / 17 / 27 / 52 / 69. Rules are in the dashboard.
- Top mismatch partner in both FC and DVS is `mukesh.alwar` — the same login the cancel-request study
  (04) flagged independently.

## Label checks (24 summaries read by hand, 2026-11-17)

- Cancel/return "farmer wanted delivery": ~5/6 right. "Farmer did not say cancel": ~4/6 (rest were
  wrong numbers / no answer).
- Hold "farmer wanted it now" was mostly evening holds after a "deliver today" promise → relabelled
  **"Farmer was ready, partner held"** (missed promise), not a mismatch.
- "Not contactable" holds: dropped/silent/wrong-number calls look like conversations, so only calls
  where the farmer gave a clear answer (CONFIRMED / ON_HOLD / CANCELLED) count against the partner.
- Partner-side reasons (no stock at store, store closed, partner issue, parcel of another area, bill
  missing) never count as "no dial" — 751 DVS no-dial holds were "Inventory not available at store".

## Open

- Flags are reasons to review, not proof. Spot-check the Mismatch-risk partners' example calls before
  any action.
- Unanswered dials after 1 Nov are invisible; refresh when the call log catches up.
- Not yet shared with ops; not committed.

## Lost orders the farmer wanted — every call read (2026-11-19)

Question (user): "215 orders could have been saved" — but an order has many calls; what if the farmer said
"deliver" on one and "cancel" on another? The section-2 verdict only checks the **last audited call in the
12 h before** each request, so it can't see that.

Method: all 260 orders flagged "Against call: farmer wanted delivery" that ended returned/cancelled.
`scripts/build_saved_order_timelines.py` lays out every status change and every audited call (921 calls, before
and after the request). Claude read each timeline and gave one hand verdict per order
(`output/saved_orders/verdicts.txt`, gitignored). `scripts/build_saved_orders.py` → card "0" on the dashboard.

| Verdict | FC | DVS | Total |
|---|---:|---:|---:|
| **Lost: farmer wanted delivery on every call with an answer** | 47 | 55 | **102** |
| Farmer refused only after the partner's own delay/refusal | 3 | 3 | 6 |
| Mixed: farmer said cancel on another call / refused part | 21 | 10 | 31 |
| Unclear: kept postponing, short of money, or agent at the door (possible handover refusal) | 28 | 42 | 70 |
| Not a real case: out of area, no stock, damaged, wrong number, already received | 20 | 31 | 51 |

- 102 = 0.9% of FC and 0.9% of DVS returned/cancelled orders. Earlier "~215" estimate was too high.
- Spread over 85 partners (max 4 each); only 13 of 102 from Mismatch-risk partners → process gap, not a few
  bad partners. Fix = farmer's own confirmation (OTP / connected call) before a cancel/return.
- Timing: median 89 min after the last "deliver" call; 41 within an hour; 99 of 102 the same day; median
  5.8 days after dispatch. "Customer does not want product" picked on 61 of 102.
- 10 orders marked returned though a call says the farmer already had it or paid (2 paid online) → stock/payment check.
- "Unclear" is conservative: agent at the door + request minutes later is put here, since a refusal at
  handover is not on any call.

## "Farmer did not say cancel" orders — every call read (2026-11-19)

The 623 returned/cancelled orders whose last call before the partner's request had the farmer asking for a
**later date** (hold by farmer, or "deliver" with a later date). Not counted in the 260. Timelines:
`scripts/build_saved_order_timelines.py "Against call: farmer did not say cancel" later_orders`; script triage
`scripts/triage_later_orders.py`; hand verdicts `output/later_orders/verdicts.txt` (gitignored). 2,165 calls read.

| Verdict | FC | DVS | Total |
|---|---:|---:|---:|
| E — farmer asked a date / said keep it, partner returned before it (often minutes after agreeing) | 38 | 58 | 96 |
| A — farmer wanted it on a call around/after the request | 8 | 3 | 11 |
| N — farmer kept postponing / short of money / away for days (hold-with-date would help) | 65 | 67 | 132 |
| R — farmer never reached: family/other person answered, partner returned anyway | 87 | 96 | 183 |
| BD — refused only after partner delay | 6 | 9 | 15 |
| B — farmer (or family) said cancel / partial | 35 | 34 | 69 |
| C — not a real case (wrong area/address, stock, wrong number, price dispute) | 35 | 46 | 81 |
| D — unclear | 11 | 25 | 36 |

- **107 more saveable orders (E + A)**, on top of the 102. Median 11 min from the farmer's last call to the
  request; 46 within 5 min. Reason picked: "Customer does not want product" 39, "does not have money" 23.
- **183 orders returned without ever talking to the farmer** — "Customer does not want product" picked on 99.
- Six calls show a **hold limit** forcing returns ("cannot hold more than 6-7 days", "hold time expired",
  "today is the last date in the system") — orders 72, 129, 362, 410, 519, 614 in the verdict file.
- Audit tag "ON_HOLD by FARMER" is often a family member answering — not the farmer's own decision.

## DVS orders archived after in-transit with a cancellation request (2026-11-19)

DVS cancellations after dispatch go through `delivery_cancellationrequest` (+ `...history`), not the package status
history: the LMD partner raises it in the app, then either the farmer confirms with an OTP or a CRM ticket goes to a
call-centre agent who accepts/rejects it (`scripts/extract_dvs_cancellation_requests.py`, ~3 MB).
2,333 October DVS orders were archived after in-transit with such a request:

| Request state at archive | Orders | LMD call: farmer wanted / asked later | no audited call in 12h |
|---|---:|---:|---:|
| Accepted by call centre (621) or farmer OTP (10) | 631 | 18 / 56 | 170 |
| **Never decided — still "requested"** | **1,618** | 62 / 135 | 484 |
| OTP never completed ("draft") | 43 | 2 / 8 | 9 |
| **Rejected by call centre, archived anyway** | **41** | 1 / 5 | 12 |

- **Correction (2026-11-20) - the table above is wrong, use this instead.** The request table's `request_status` often
  still says "requested" after a decision; read the decision from the request HISTORY (last accepted/rejected row up to the
  archive). Done that way (user challenged "never decided" - rightly):
  - 1,917 accepted by a named call-centre agent (platform "System" = CRM sync), and **every one was archived in the same
    minute it was accepted**. A median of 67 h passed between the LMD partner raising the request and the call centre accepting it.
    703 were accepted with "Customer not available / contactable", so the cancel was approved without reaching the farmer.
  - **128 rejected by the call centre (88 "reject and deliver", 40 "reject and hold"), then archived by the LMD partner
    anyway**: 27 within an hour, median 24 h. E.g. STORE_261013788866: rejected 13 Oct 11:01, archived 11:02.
  - 285 Farmer-OTP orders have no decision row; 259 were archived in the same minute the request was raised, and the
    calls show the farmer reading the code out.
  - There is no "System archives after N hours when nobody decides" path; that earlier reading was wrong.
- (Original, wrong note, kept for history:) 1,288 of the never-decided were archived by the System a median 69 h after the request — the request goes
  through by default when no one decides it.
- 231 accepted with the reason "Customer Not Available / Contactable" — the call centre accepted without reaching the farmer.
- Call-centre rejections across all DVS requests include 192 "Customer did not request cancellation".

## DVS archived orders, every call read (2026-11-20)

287 of the 2,333 DVS archived orders had an LMD call saying the farmer wanted delivery (83) or asked for later (204).
242 were already read in the saved_orders / later_orders rounds. The other 45 were read call by call
(`scripts/build_dvs_archived_timelines.py` -> `output/dvs_archived/`, verdicts + levers local only):
cancel after "deliver" 14 · at the door 9 · never reached 6 · can't take today 4 · returned before the farmer's date 2 ·
farmer said no 4 · not saveable 5 (duplicate, wrong part, stock out, variety doubt, partial delivery not allowed) · unclear 1.
So 16 more are lost for sure. They are added to `save_an_order.html` as a third set, "DVS cancel request" (928 orders in all,
225 lost for sure), along with a card showing how DVS cancel requests close.
Order 261013849626: the call centre rejected the LMD partner's cancel twice ("farmer did not ask"). The farmer then set delivery
for that day, and the LMD partner cancelled again through the OTP path the same afternoon.

## Assumption check on the save-an-order dashboard (2026-11-20)

The user asked to check every assumption behind `save_an_order.html`. Results:

| # | Assumption | Result |
|---|---|---|
| 1 | Times are IST wall-clock | Confirmed: for 8,910 hold calls, the APP "hold" most often lands 0-5 min after the call (4,619); no 5.5 h bump. Request-history rows match status rows to the minute. |
| 2 | Reason text readable | Confirmed, all 21 readable. 4 Gujarati reasons lost in export now recovered from the reason id. |
| 3 | DVS decisions | Read from the request history, not `request_status` (stale). Fixed earlier the same day. |
| 4 | Verdicts from audit summaries | All 225 then "lost for sure" re-read against full transcripts (`llm_transcripts.lmd_transcription_data`, 0.12 GB, 98% coverage): 193 confirm, 22 weaker, 10 contradict. 20 moved out by the page's own rules. |
| 5 | Farmer's words = intent | Answered by #4 (farmer's own words read). 12 weaker cases remain in fixes 1-2, flagged in the notes. |
| 6 | Only audited calls seen | 104 of 2,553 connected calls (4%) have no audit. 2 sure orders have an unheard unaudited call just before the request (flagged). 164 orders can't be checked (call log ends 1 Nov). |
| 7 | "Farmer" speaker may be family | Of the 207 sure orders, 16 rest on a family member's or middleman's word. Cases where the speaker wasn't the orderer at all were moved to "not reached". |
| 8 | One reader | Transcript re-read of 225 (above), plus a random 40 from the other groups: 38 confirm, 2 misgrouped (both moved into fixes 1-2). |
| 9 | 12 h starting filter | Floor, not the full size: 1,772 "talked, no clear answer", 1,123 after-1-Nov, 732 not reached, 458 partner-decided, ~4,600 returned without a request were never read. |
| 10 | Estimated call end | On 150 calls with an exact end: within 2 min for 128, within 10 min for 148, median error 0. |
| 11 | OTP read-out claim | 141 of the 285 no-decision OTP orders have an audited code exchange in the 30 min before archive: 120 called a cancel code, 18 a delivery code. 93 have no call near the archive. |
| 12 | Denominator | 11,120 (FC 5,157 + DVS 5,963), all 928 inside it. Status on 20 Nov: 1 order now delivered, 1 back in transit, 5 still requested, 4 between warehouses (flagged). |

Net: lost for sure 225 -> **207** (fix 1: 118, fix 2: 89). Notes on each order carry `[transcript confirms / weaker / contradicts: ...]`.
