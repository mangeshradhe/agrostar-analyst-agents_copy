# Signal Engine goals for LMD calls (set 2026-10-06)

Ops-team insights. Two separate populations, **never blended**:
- **FC packages** = code starts `SI…` (dispatched from the FC).
- **DVS packages** = code starts `STORE_…` only.
- Excluded from both baselines (user, 2026-10-06): `U…` = B2B orders, `CI…` = COCO orders, plus `RP`, `RR`.
Both are delivered by LMD partners; if not delivered, the LMD partner returns them.
Partner = `delivery_shippingpackage.to_franchise_id` (no name lookup used; names are personal data).

Status flow: `created → verified_by_ops → package_manifest_created → in_transit → verified (= pickup) → delivered`.
Hold = `hold` / `hold_by_saathi`. Return = `return_requested … returned / returned_by_lmd`.
Hold reasons in the status table are opaque UUIDs — the call audit reason codes are the only readable "why".

## The four goals (do not drop any)

1. **Cut cancel/return %** — orders cancelled after packing (in-transit) or returned after pickup (verified).
2. **Cut HOLD %** — holds before pickup (pre-verified) and after pickup (post-verified). **Started first; gets its own dashboard tab.**
3. **Cut delivery TAT** for delivered orders (created → delivered).
4. **Cut pickup time** — in_transit → verified.

## Baselines (packages updated since 2026-08-01; recomputed 2026-10-06 after dropping U* and CI*; `sql/hold_baseline.sql`)

| | FC (`SI`) | DVS (`STORE_`) |
|---|---|---|
| Packages | 78,531 | 41,545 |
| Calls on them | 16,916 | 11,109 |
| Reach verified | 93.9% | 76.7% |
| Held pre-pickup | 0.0% | 36.8% |
| Held post-pickup (of picked up) | 41.1% | 28.2% |
| Return activity | 39.9% | 26.7% |
| Cancel requested | ~0% | 3.1% |
| Ends delivered / returned | 50.7% / 31.3% | 48.7% / 23.8% |
| In-transit -> verified median / p90 | 73h / 161h | 65h / 257h |
| Created -> delivered median / p90 | 161h / 381h | 99h / 286h |
| Delivered TAT with hold vs without | 242h vs 127h | 169h vs 57h |

Called packages look worse (FC: 67% post-hold) — selection effect (calls happen when something is wrong). Use not-called rates as the true baseline; use calls only for reasons.

## Pareto by partner (franchise)

See the Goals tab (live numbers from `output/lmd_goals_data.json`). The DVS Pareto was recomputed after the STORE-only change; the older mixed-set figures were dropped.

## Sales-transcript reading: Sobol sampling plan (size 600, user-approved 2026-10-06)

We cannot read all sales transcripts, so sample with a Sobol low-discrepancy sequence (scipy `qmc.Sobol`, scrambled, fixed seed) over these dimensions, so every corner of the space is covered:
segment (FC/DVS), partner Pareto tier, state, product group, outcome (delivered / held / returned), TAT band, order value, call count.
Draw by outcome-balanced strata; then Claude reads each sampled sales transcript (transcript-only, per `02-sales_call_reading_plan.md`) and we correlate sales-call signals (promised date, farmer availability, intent strength) with later hold/return. Report sample size and a confidence note with any conclusion.

## Status
- [x] Status names confirmed, FC/DVS baselines, partner Pareto (this file)
- [x] Goals tab built (2026-10-06): one tab, all 4 goals, FC/DVS toggle, partner Pareto with names, action items. Source `scripts/build_goals_data.py` -> `output/lmd_goals_data.json`. Not yet checked in a real browser.
- [x] Sobol sample DRAWN (2026-10-06): `scripts/draw_sobol_sample.py` -> `output/sobol_sample_600.json` (6 slices x 100, seed 42, reproducible, 600 unique orders, 263 partners). 10 were already read in the old Mustard pass.
- [x] Sobol sample READ (DONE 2026-10-06: 599 unique calls read; final write-up below) — read lean, B2B-style (short record per call), see how-to-read note below
- [ ] Partner target list (after DVS "partner" meaning is checked)
- [ ] Goals 1, 3, 4 deep dives

## How to read the 600 (decided 2026-10-06)
B2B reading was fast because each read was a ~650-byte record and transcripts were read in big chunks with no per-call quote validator. The LMD plan's record is ~3,600 bytes with a validator. For this sample use a lean record: promised delivery date/time, who receives, farmer intent strength, anything promised about delivery, product+price discussed, plus one verbatim quote. Keep the quote check but make it a script, not a manual step.

## Reading resume steps (Sobol 600)
1. `/usr/bin/python3 scripts/sobol_show.py 30000 > <scratchpad>/chunk.txt` prints the next unread transcripts (about 2-4 calls). The queue interleaves the 6 slices, so any finished subset is balanced.
2. Read each one. Write one JSON line per call: call_id, lang, delivery_promise, receiver (farmer/family/other/not_discussed/unclear), intent (strong/moderate/weak/unclear), concerns[], agent_promised, quote (verbatim), optional note.
3. `/usr/bin/python3 scripts/sobol_save.py <<'E' ... E` validates the quote against the transcript and appends to `output/sobol_reads.jsonl`; failures go to `output/sobol_reads_rejected.jsonl`.
Cost seen: about 0.3M tokens per 50 calls (so about 3.5M for all 600).

## First 51 reads (directional only, about 8-9 per slice)
- Weak intent: clean 1 of 17 (6%), held 7 of 17 (41%), returned 10 of 17 (59%). Strong intent appears almost only in clean and held.
- Concerns seen most: price (26 of 51), delivery timing / farmer away (18), delivery access / address / phone (14), trust and past experience (12), over-selling (12), no need now (11), cash (6).
- Patterns worth testing at full size: agent books an order the farmer said he did not need yet; agent pushes quantity above what the farmer asked (1-2 bags becomes 3); agent places the order on hold or says "cancel later"; farmer expected a free gift (torch) but is billed; village has no LMD partner so the farmer must collect; farmer's phone off or single number.

## Checkpoint 2: first 100 reads (34 clean, 33 held, 33 returned; directional only)
- Weak farmer intent: clean 3 of 34 (9%), held 11 of 33 (33%), returned 19 of 33 (58%). Strong intent: clean 10, held 4, returned 0.
- Keyword-tag counts (crude, concerns field only): price is common in all three groups (36-56%), so it does not separate them. What separates returned/held from clean: "no need now / field not ready" (clean 9%, held 18%, returned 27%), "past order or gift or cashback never delivered" (15%, 30%, 27%), "delivery shut at his place / pickup far" (12%, 24%, 24%), "no cash now" (6%, 15%, 12%).
- Repeated pattern: agent says minimum order Rs1000 (or Rs3000 for lucky draw) and adds products or bags the farmer did not ask for.
- Repeated pattern: agent books now and says "cancel later" or "I will hold it", even when the farmer said the field is not ready or he has no cash.

## Checkpoint at 300 reads (100 per slice; directional only)
- Weak farmer intent: clean 6 of 100, held 36 of 100, returned 52 of 100. Strong intent: clean 32, held 8, returned 4.
- Crude concern tags (concerns + note text): "needs it later / no cash / not ready" appears in 40% of returned vs 22% of clean; "order grew past what he asked / minimum-order top-up" 31% of returned vs 22% of clean.
- New repeating patterns: agent tells farmer to refuse an older order (7443156049); farmer's village not served so pickup is 4-300 km away via a bus stand or another town (7450958521, 7418549755, 7469176765, 7459939002); farmer says earlier parcels never reached him and the local partner does not answer (7425506948, 7412992885); order built to burn expiring wallet points (7443574156, 7462969594).
- Display change same day: Goals tab partner tables now show Active/Inactive (from the 403-login list of 2026-10-06, `output/lmd_active_franchises_2026-10-06.txt`) and State instead of Group.

## Checkpoint at 350 reads (about 117 per outcome group; directional only)
- Weak farmer intent: clean 8 of 117 (7%), held 39 of 117 (33%), returned 59 of 116 (51%). Strong intent: clean 40, held 13, returned 5. FC and DVS look the same (returned 50% vs 52%, held 33% vs 34%).
- Same pattern as at 300; the gap is stable, so the signal is not noise.
- New repeating patterns in this batch: agent adds a product to reach the Rs999 delivery minimum (7464443566); agent says "I will ask the partner to hold if you have no cash" or "send it late" (7413654771, 7434019530); village not served so drop point is 12-20 km away (7456764116, 7436966575, 7423026676); a Rs100 advance asked online from a farmer who cannot pay online (7408867643); farmer's earlier order never came (7390991862, 7418411244, 7455231468); one order split into drops on different dates (7474591943).
- Display change: inactive partners now show a State too, taken from where most of their orders were shipped, marked with *.

## Checkpoint at 450 reads (151 clean, 150 held, 150 returned; directional only)
- Weak farmer intent: clean 10 of 151 (7%), held 49 of 150 (33%), returned 74 of 150 (49%). Strong intent: clean 59 (39%), held 23 (15%), returned 7 (5%). The gap is unchanged since 300 reads.
- FC and DVS again look the same (returned weak 48% FC vs 51% DVS; held 33% vs 32%).
- Crude tag counts on concerns + note text (shares of each group): "no cash / wants later" clean 10%, held 23%, returned 26%. "Village not served / far pickup" clean 7%, held 13%, returned 16%. "Order grew / top-up" clean 17%, held 19%, returned 21%. "Earlier order late or never came" is flat (9%, 9%, 11%) so it does not separate the groups.
- New patterns this stretch: agent asks a Rs100-500 online advance before sending to an unserved village (7408867643, 7421742623, 7439069793); agent confirms an order after the farmer said he would decide later or ask family (7433329684, 7408867436, 7447211146); agent says the Rs1000 minimum order to add a product (7464443566, 7438578149); agent builds a bigger kit than the farmer's land needs (7438719465, 7455553706); wrong product or wrong state/pin code on an earlier parcel (7464660466, 7455211496).

## Checkpoint at 500 reads (167 clean, 168 held, 167 returned; directional only)
- Weak farmer intent: clean 10 of 167 (6%), held 52 of 168 (31%), returned 80 of 167 (48%). Strong intent: clean 67 (40%), held 27 (16%), returned 8 (5%). The gap has not moved since 300 reads.
- FC and DVS look the same again: weak 8% vs 4% (clean), 31% vs 31% (held), 48% vs 48% (returned).
- New patterns this stretch: agent books anyway after the farmer said "do not finalise" or "I will call back" (7434062605, 7425542231, 7382619378); agent promises to send the parcel late because the farmer has no cash (7409824477, 7459033989); agent adds products to a farmer who said he has no pest problem (7432931794, 7459030895); agent-initiated call to burn expiring wallet points (7447724620, 7459030895); price quoted earlier differs from final bill (7422452156, 7448160556); farmer's district not served, goods sent to a far bus stand and online payment demanded first (7473869530).

## FINAL WRITE-UP: 599 calls read (2026-10-06)
The sample has 600 rows but two rows share one call_id, so 599 unique calls were read: 199 clean, 200 held, 200 returned (FC 99/100/100 and DVS 100/100/100 for clean/held/returned). Every read has a verbatim quote checked by script (       2 quote checks failed during the whole pass and each was fixed and re-saved).

**Headline (farmer intent on the sales call, read by Claude, transcript only)**
| Outcome | Reads | Weak | Moderate | Strong | Unclear |
|---|---|---|---|---|---|
| Clean | 199 | 11 (6%) | 100 | 82 (41%) | 6 |
| Held | 200 | 59 (30%) | 101 | 36 (18%) | 4 |
| Returned | 200 | 90 (45%) | 94 | 11 (6%) | 5 |
By segment, weak share: FC clean 8%, held 27%, returned 45%; DVS clean 3%, held 32%, returned 45%. FC and DVS behave the same. The gap was stable from 300 reads to 599.

**Crude tag shares (keywords over each read's concerns + note; directional only)**
| Pattern | Clean | Held | Returned |
|---|---|---|---|
| Earlier order late, lost or wrong | 26% | 30% | 42% |
| Village not served / far drop point | 14% | 12% | 22% |
| Agent grew the order or added items | 20% | 30% | 30% |
| Farmer wants to wait / ask family / not ready | 16% | 22% | 22% |
| Agent booked after refusal or hesitation | 14% | 14% | 18% |
| No cash now | 3% | 8% | 8% |
| Price haggling | 49% | 40% | 36% (does not separate; clean haggles most) |
| Wallet points / coupon / lucky draw talk | 39% | 38% | 40% (flat; just how agents sell) |

**Patterns with verbatim quotes (call id, farmer's words)**
1. Farmer says no cash now, order booked anyway: 7433298346 "Is samay paise nahin ati keo jane vali hai ath das din men nahin"; 7452279704 "Ha pan te divase pagar na thigh to pachhi shun kare e bhai."; 7409824477 "na meodam ata sadhya paise nahi"; 7439001672 "paise ki vyavastha nahi hai".
2. Farmer says not now, order placed: 7386572869 "sar ji ab abhi to ek mahina ki abhi data se ek dedh mahina lagega november men"; 7379257613 "Abhi to dhan nikal raha hai."; 7382619378 "abhi to nahin hai, koi bhi aisa kabhi hoga to main call kar lunga"; 7425542231 "fir sham ko main call karata hun".
3. Farmer said "do not finalise" or hesitated and agent kept going: 7434062605 "order final nakar sangato nahi Sar"; 7413777176 "nahin bade khete main ye puchh raha hun main to vaise hi janakari keo lie"; 7433588596 "kal kal karava dunga or book achchha".
4. Order grew past what the farmer asked: 7421741526 "Nahin filahal mere ko do kg chahie" (bill became Rs3414); 7436968496 "thik laga to do kilo kar do" (3 kg + tonic); 7464660250 "do do bigha keo lie kar dijie book" (Rs2050 became Rs3030 for the Rs3000 lucky-draw line); 7418428187 "one, two chhe levanun chhe etale to phone" (wanted 2 bags, agent asked 4).
5. Earlier order late, lost or wrong: 7443580789 "madam late bahu no karavata"; 7437428804 "adhi amhi order kelati don tarakhela order kelati pan ajun ti order nahi ali"; 7421745900 "lucky draw men nam dal rahe hain four aya hi nahin si"; 7448061156 "bhaiya agrostar se mera bharosa".
6. Village not served, far drop point, shop or bus stand: 7473869530 (goods to a bus stand 80 km away, online pay first); 7429702374 "ham bata denge aj kaise kar le kar bata denge"; 7446929969 "usako complete kar do abhi nikalenge to vahan to utha lenge"; 7459368255 "ho thik ahe" (drop 20-25 km away).
7. Agent calls to burn expiring points, farmer did not ask: 7447724620 "paise nahin hai vo point point keo to"; 7452270572 "thik hai. Bhej do." (wanted 1 litre, bill grew with Bhumika).

**What this means for ops (proposed pre-dispatch checks, to test not to assume)**
- Check 1: a farmer who says "not now", "no money", "ask my son" or "call you back" should not get a confirmed order; make it a hold-for-callback state. About 3 in 10 held/returned calls carry this, against under 2 in 10 clean ones.
- Check 2: flag orders where the final bill is 30%+ above what the farmer first asked for (upsell). 30% of held and returned vs 20% of clean.
- Check 3: block or flag village names that are not on the partner's served list before the call ends. Returned orders carry this almost twice as often (22% vs 14%).
- Check 4: if the farmer has an earlier order that is late or lost, call about that first; do not sell on the same call. Returned 42% vs clean 26%.
- Checks 2 and 3 are the cleanest. Price haggling and points talk are not signals.

**Limits.** Reads are one model's judgement from transcripts; the tag shares are keyword counts and will miss things; intent labels were not double-checked by a second reader; the calls come from orders that had a transcript (selection effect, called vs not called). Treat the 41% / 30% / 45% intent gap as the main result and the tag table as direction only.
