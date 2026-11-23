# 06 · Can a return be predicted while the order is still active? (2026-11-20, in progress)

Goal (user, 2026-11-20): from the LMD partner's behaviour (status trail) plus the calls and their verdicts, flag an
active order that is likely to be returned if nobody acts. First predict accurately, save predictions, check outcomes,
then tune. Covers FC and DVS together. Not used: the farmer's past orders or returns (the user says these have no value)
and daily capacity. Where flags go is decided later. For now only the user and Claude see this work.

## Facts established on the way

**Committed delivery date** = `prod_db_views.order_management_ordermetadata.order_delivery_date`. It is an INTEGER of
epoch ms at IST midnight, so add 5:30 before taking the date. Join on `ordermetadata.order_id =
order_management_order.sales_order_id`. The farmer and the LMD partner both see it in their apps. The gap from the order
to the committed date is usually 4–7 days (mode 5). `delivery_shippingpackage.scheduled_date` is only the latest
hold-until date; it is not the committed date.

October, committed date vs actual (34,984 orders):
- 55.4% of delivered orders arrived on time or early (FC 52.1%, DVS 60.0%).
- 5,720 orders were 4+ days late.
- 33.8% were never delivered.

**lmd_service_v2 rules** (read in the `lmd_service_v2` service code repo, last commit 85d48353, 16 Nov):

| Rule | Where in the code |
|---|---|
| 15-day window (`AUTO_APPROVAL_B2C_RETURN_REQUEST_DAYS`); the hold limit uses the same value | `conf/environment/env.py:199` |
| The clock starts at the first `in_transit` for STORE_ packages, otherwise at the first `verified` | `lastmiledelivery/core/package_hold_days_calculator.py` |
| Per-hold limit: AGROSTAR 7 days, INSTITUTIONAL 4. Only the app enforces it | `constants/hold_limit_constants.py` |
| A cron job releases holds at about 01:10 with a WEB "verified" or "in_transit" row | `cronhold.py` |
| From day 15, a return from the app is approved instantly | `delegators/package_update_status_delegator.py:239` |
| CRM tickets auto-approve at first inward + 14 days, 20:30 | `celery/return_request_ticket_creation.py:101`, `cancellation_request_ticket_creation.py:111` |

Delivery is never blocked.

Checked against October data:
- 0 holds were placed on day 15 or later, and no hold lasted more than 7 days before release.
- Delivered on day 15 or later: FC 879, DVS 684.
- Instant returns on day 15+ with no request: FC 1,222, DVS 419.
- Auto-approvals on day 14 at about 21:0x: FC 448, DVS 45.
- **Not explained:** returns on days 0–14 with no request (FC 1,091, DVS 392).

**Late deliveries vs committed date, October.** This uses the machine-made audit and has not been checked by hand.

| Late group | FC | DVS |
|---|---:|---:|
| A: reached the LMD partner after the committed date | 1,309 | 2,117 |
| B1: farmer asked to wait | 1,403 | 598 |
| B2: calls, but no delay from the farmer | 2,890 | 927 |
| B3: no audited call | 857 | 222 |
| **Total** | 6,459 | 3,864 |

**DVS orders returned on day 15 with no review** (416 STORE_ orders; 215 were returned exactly on day 15).

Last call before the return:

| What the calls showed | Orders |
|---|---:|
| No confirm and no farmer cancel | 173 |
| Farmer confirmed earlier | 82 |
| Farmer said cancel | 74 |
| Last call was a confirm | 46 |
| No call | 41 |

I read the 46 "last call was a confirm" orders from their audit summaries. These verdicts are "very likely", not
certain:
- 29 lost: the farmer wanted the order.
- 6 money unclear, 4 other unclear.
- 3 the farmer said no, or stock.
- 2 reversed and delivered.
- 2 the farmer says he already received it.

Examples: STORE_261013777826, 817065, 801339, 786377, 809319, 808368. Working files are in
`output/session_20261120/` (`dvs_day15*.json`, `dvs46.txt`).

**Bug fixed: Saathi calls were leaking in.** `to_saathi` is a JSON boolean, but three scripts compared it to the
string `"True"`, so 971 Saathi calls got through. The scripts are `build_dvs_archived_timelines.py`,
`build_saved_order_timelines.py` and `build_save_order_dashboard.py`. 21 of the 928 orders on the dashboard were
touched. **`save_an_order.html` has not been rebuilt yet, and those 21 verdicts still need re-checking.**

## Method

- **Snapshots.** `scripts/build_return_risk_snapshots.py` writes one row per (order, IST day) while the order is active,
  with only what was known at 23:59:59 that day.
  - Active means: before the first `delivered` or first return-flow status. Open requests still count as active.
  - Outcome: delivered or returned. Orders still open are left out.
  - The LMD partner's return rate uses only that LMD partner's orders that ended before the snapshot day, smoothed with
    K=10.
  - The call log is not used, because it stopped on 1 Nov and could not feed live scores.
- **Order data.** `scripts/extract_order_extras.py` pulls committed date, COD, order value and items/groups (~1.9 GB).
  The first version was one combined query; on 33k orders BigQuery stopped it after 65 minutes
  (`billingTierLimitExceeded`, CPU). Split into 4 simple queries, it takes 23 seconds.
- **Score.** `scripts/analyze_return_risk.py` runs logistic regression and gradient boosting (seed 0).
  - "EARLY" means only days before any return or cancel request. That is the part we could still prevent.
  - Two tests:
    - Train on orders dispatched 1–15 Oct, test on 16–31 Oct.
    - Train on all of October, test on November (`--test return_risk_nov`).
- **Data folders:**
  - `output/partner_funnel/`: October, 33,127 ended orders, 31.3% returned.
  - `output/return_risk_nov/`: November up to the pull, 8,766 ended orders, 25.4% returned.
  - Reports and models: `output/return_risk/*_report.txt` and `*_model.json`.

## Results

**Single signs, October.** "Returned" is the share of orders that ended returned when the sign showed up on any active day.

| Sign | Orders | Returned | Without the sign |
|---|---:|---:|---:|
| Return/cancel request raised | 6,047 | 92.5% | 17.6% |
| Call: product not required | 1,222 | 91.0% | 29.0% |
| Call: late-delivery complaint | 777 | 88.5% | 29.9% |
| Farmer said cancel on a call | 3,024 | 85.0% | 25.9% |
| Call: farmer denies ordering | 801 | 71.0% | 30.3% |
| 11+ days on the 15-day clock | 6,287 | 63.8% | 23.7% |
| 3+ days past committed date | 11,782 | 52.3% | 19.7% |
| Hold: not contactable | 3,802 | 49.5% | 28.9% |
| LMD partner return rate ≥ 40% | 6,685 | 43.5% | 28.2% |
| **Runs the other way:** silence > 48 h after a yes | 2,686 | 28.7% | 31.5% |
| **Runs the other way:** hold ≤ 6 h after a yes | 2,140 | 23.4% | 31.8% |
| **Runs the other way:** farmer confirmed on a call | 6,978 | 21.4% | 33.9% |

**Payment type matters a lot.** Prepaid orders almost never return (Oct 0.0–0.7%, Nov 0.4–0.7%). COD orders return
at 31–41% in October and 27–31% in November. Mustard orders: 39.7% in Oct, 31.7% in Nov. Because prepaid is so easy to
call, the fair test is COD orders only.

**Score quality, EARLY rows** (0.5 = coin flip, 1.0 = perfect):

| | Oct 16–31 test | Nov test |
|---|---:|---:|
| All orders | 0.724 | 0.712 |
| **COD only** | **0.686** | **0.671** |
| COD return rate (a random guess) | 33.7% | 28.5% |

**Order flags** ("flagged" = the score crossed the threshold on some day before any request):

| Threshold | Oct flagged | Oct right | Oct returns caught | Oct lead (days) | Nov flagged | Nov right | Nov returns caught | Nov lead (days) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.6 | 3,939 | 53.3% | 40.5% | 8 | 937 | 52.0% | 22.4% | 6 |
| 0.7 | 2,173 | 61.3% | 25.7% | 7 | 400 | 60.8% | 11.2% | 5 |
| 0.8 | 888 | 73.6% | 12.6% | 6 | 107 | 71.0% | 3.5% | 4 |

Biggest weights: COD (+), days since dispatch (+), farmer confirmations (−), farmer said cancel (+), Mustard (+),
LMD partner return rate (+).

**Verdict so far.** The score is stable from month to month, but only moderate. A flag is right about 6 times in 10, and
a flagged order is about twice as likely to be returned as a normal COD order. But it catches few returns. None of the
LMD partner behaviours expected to matter (a hold after a yes, silence after a yes) carries weight.

The November test covers only orders that had already ended, so it leans toward quick endings. Rerun it once November
has closed.

## Next steps (agreed order, not started)

1. **Save daily predictions for active orders.** Score every active order each day and save a dated file with the top
   reasons, then check outcomes later. This needs a version of the snapshot builder for open orders. First confirm that
   audits still arrive daily, since the call log stopped on 1 Nov.
2. **Read transcripts for about 150 October COD orders scored 0.4–0.7** (half returned, half delivered), to find signs the
   audit flattens: a weak yes, an LMD partner who didn't push, money raised in passing, a date the farmer gave that was
   ignored. Turn the clear ones into features and retest.
3. **Open question for the user:** what hit rate and warning time is "good enough" to act on? For example, 7 in 10
   right with 3+ days of warning.
4. Rebuild `save_an_order.html` after the to_saathi fix and re-check the 21 orders it affected.
5. Still open from before:
   - Signal 1 questions B–D.
   - Does early delivery cause returns? Check from transcripts.
   - The 1,091 FC + 392 DVS returns on days 0–14 with no request: find every code path in lmd_service_v2 that writes
     `process_for_return`.
   - The November save-an-order dashboard.
