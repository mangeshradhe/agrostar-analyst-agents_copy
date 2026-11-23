# Cancellation requests vs LMD calls — 1 to 25 Oct 2026

Question: whenever a package went to `cancellation_requested`, was the farmer called, and what
was said on that call?

Data pulled 2026-10-27. Scripts: `scripts/extract_cancel_requests.py` (pull),
`scripts/analyze_cancel_requests.py` (numbers). Per-request table:
`output/cancel_requests/event_table.json` (one row per request, with the linked call's audit
fields, summary and recording link).

## How many requests

- **2,210 requests on 1,873 orders** (1–25 Oct). 1,615 orders had one request; 258 had 2–6.
- **All raised by the LMD partner in their app** (`platform = APP`, `channel = FR`), by 258
  different partner logins. None came from the farmer or the call centre.
- Package types: `STORE_` (DVS) and a few `CI` (COCO). **No `SI` (FC) package had a
  cancellation request**.
- What came next: 1,406 went to `archive` (looks like the cancel was approved), 510 went back to
  `in_transit`, 148 to `hold`, 146 still waiting.

**Reason codes are readable now.** The `reason` UUID on the status history maps to
`prod_agroex_db_views.delivery_localisedstring.string_id_id` (en/hi/mr/gu text). Map saved in
`output/cancel_requests/reasons.json`. Top reasons the partner picked:

| Reason picked by partner | Requests |
|---|---:|
| Customer does not want product | 1,157 (52%) |
| Customer not available / contactable | 327 (15%) |
| Customer does not have money | 221 (10%) |
| Parcel of another area | 165 |
| Product / parcel issue | 96 |
| Late delivery | 85 |
| Wrong / duplicate order | 50 |
| Delivery location / route issue | 49 |
| Other 4 reasons | 60 |

## Was there a call?

A call counts if it ended up to 12 h before the request (or up to 15 min after, for clock
noise). In practice the partner raises the request **0–3 minutes after hanging up** — the
call and the request are one action.

| Period | Requests | Connected call with audit | Call tried, not connected | No call seen |
|---|---:|---:|---:|---:|
| 1–15 Oct (call log available) | 1,250 | 995 (80%) | 193 (15%) | 62 (5%) |
| 15–25 Oct (audits only) | 960 | 783 (82%) | — | 174 (18%) |

After 15 Oct the call log has no data, so unanswered attempts can't be seen. The 18% "no call
seen" in that period is roughly the 15% + 5% of the first half added together.

## What the call says

Each request was put in one bucket using every audited call in its window:

| What the call shows | Requests | Share | Order now `archive` |
|---|---:|---:|---:|
| A. Farmer said cancel | 755 | 34% | 649 |
| B. Cancel pushed by the partner, farmer went along (too far, pay-before-open, etc.) | 123 | 6% | 103 |
| C. Farmer wanted the delivery — now, or on a later date | 323 | 15% | 212 |
| D. Hold / "call me later", farmer did not refuse | 86 | 4% | 66 |
| E. No real conversation (dropped, silence, IVR hold tone, wrong person) | 491 | 22% | 400 |
| F. Call tried, never connected | 196 | 9% | 163 |
| G. No call at all | 236 | 11% | 188 |

**Only 34% of cancellation requests are backed by a farmer saying "cancel" on the call.** Add
B and it's 40%. The other 60% are requests where the farmer wanted the parcel, asked for a
later day, or was never actually spoken to.

At order level: 1,523 of 1,873 orders are now `archive`. **914 of them never had a call where
the farmer said cancel.** 250 of those had a call where the farmer wanted delivery or a later
date.

### "Customer does not want product" is used as a default

Of the 1,157 requests coded "does not want product", only 552 (48%) had the farmer actually
say so on a call. 193 had no real conversation, 194 had no connected call, and 109 had a farmer
who wanted the delivery. "Customer not available" (327) is similar: 41 had a farmer who was
reached and wanted delivery.

## Is the audit right? (transcripts read by Claude)

42 transcripts read in full:

- **30-call stratified sample** (8 confirmed, 8 hold, 8 follow-up, 6 cancelled). The audit's
  outcome matched what was said in all 30.
- **12 more from bucket C**, all now archived. About 9 of 12 clearly show the farmer wanting
  the parcel. The other 3 are mixed: one item cancelled and one kept, a farmer who wanted to talk
  to an officer first, and a farmer who refused to collect from town. **Read bucket C as about
  240 real cases, not 323.**

Typical bucket C and D calls:

- Farmer: "Ho, gheun ya" (yes, bring it) and gives a landmark. Request raised 7 min later as
  "Product / parcel issue". Order archived. (261013790421)
- Partner asks for the cancel OTP. Farmer: "send it tomorrow, it's final". Request raised anyway
  as "No money". Archived. (261013780183)
- Son: "Dad is out today, it's Sunday, come tomorrow". Coded "Wrong / duplicate order".
  Archived. (261013783508)
- Farmer: "Are lenge, order kyu nahi lenge… do char din me" (of course I'll take it, in 2–4
  days). Coded "No money". Archived. (260913736785)
- Wrong number answered. Coded "Customer does not want product". (261013777861)
- Farmer complains a previous rider snatched the parcel back when he asked for time to get
  cash from home. Coded "does not want product". (261013785708)

The common pattern: **the farmer asks for a later day (tomorrow to 8 days), and the partner
raises a cancellation instead of a hold.**

## Partner logins

258 logins raised requests. Among the 60+ logins with at least 15 requests, the share of
requests not backed by a farmer cancel (buckets C–G) ranges from about 20% to 100%. The worst:

| Login | Requests | Farmer said cancel | Wanted / hold | No conversation / no call |
|---|---:|---:|---:|---:|
| mukesh.alwar | 100 | 16 | 8 | 73 |
| durga.ram1 | 44 | 2 | 12 | 30 |
| sumer.singh | 41 | 7 | 3 | 31 |
| manoj.zore | 30 | 1 | 2 | 26 |
| rakeshkumar.ghorawal | 27 | 6 | 14 | 7 |
| mahebubkha.pathan | 23 | 2 | 0 | 21 |
| hanuman.ram | 15 | 0 | 8 | 7 |

Logins like raguveer.singh (15 of 19 backed) and hariom.pandeyrobertganj (20 of 29) show it
can be done properly.

## Resume here

Open next steps (user hasn't picked yet): (1) Claude reads every call in buckets C and E, not just the
audit; (2) dashboard tab with recordings per partner login; (3) list the 42 bucket-C requests still in
`cancellation_requested` for ops callback; (4) re-run once the call-log sync is fixed. Refresh order:
`extract_cancel_requests.py` -> `extract_cancel_requests.py --recording-times` -> `analyze_cancel_requests.py`.
`output/` is gitignored, so the pulled data lives only on this machine.

## What to do (who, what)

- **Ops/LMD team — block or review cancel requests without a real conversation.** 923 requests
  (E+F+G, 42%) had no real talk with the farmer. A rule like "a connected call of 30+ seconds
  must come before a cancel request" would stop most of these. Urgent: these orders are being
  archived.
- **LMD team leads — coach the top logins above.** Start with mukesh.alwar (73 of 100 with no
  conversation). Use `event_table.json` to pull their recordings.
- **Product — make "later date" a hold, not a cancel.** In bucket C and D, the farmer asked for a
  later day and the partner raised a cancel. The app should offer "farmer wants it on <date>" as
  a hold option, so it doesn't end up as "does not want product".
- **Ops — recover bucket C orders still open.** 42 bucket C requests are still in
  `cancellation_requested`. Call these farmers back before approving.

## Caveats

- `lmd_call_audits` has no call time. Call end = S3 recording upload time − 3.3 min (21 of 25
  checked against the call log). All tables store IST wall-clock time.
- `intelliphone_calls_insights` (call log) **stopped getting rows on 15 Oct 2026 ~11:08 for the whole
  table** (checked 2026-10-28, not just our orders), while audits continue daily. After that, unanswered
  attempts can't be seen. Ask data/engineering why the sync stopped; re-run the scripts once it's back.
- Calls are matched at order level (any package of the order) inside a 12 h window. A farmer
  could have said "cancel" in an earlier call, in person or on another number. Buckets E–G mean
  "not on a recorded call", not "never said".
- `archive` as "cancel approved" is inferred from the status sequence. It isn't documented.
- Buckets come from the LLM audit. 42 reads support them, but bucket C is about 75% clean.
