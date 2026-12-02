# Reading guide for B2C farmer calls (AgroStar, Oct 2026)

You are one of several readers. You READ each transcript yourself, in your own head, and write one JSON record per call.
Do not write regex or keyword code to classify calls. Do not use any disposition label. Use code only to print calls and to save your records.

## Commands (run from the `b2c_oct_signals/` folder of this repo)
- Print calls:  `/usr/bin/python3 -I scripts/show.py output/shards/shard_NNN.json START END`   (A: = agent, F: = farmer. Speaker labels sometimes flip mid-call: judge who is who from what is said. The farmer is the person with the crops.)
- Save records: write a JSON list to a scratch file, then
  `/usr/bin/python3 -I scripts/save_reads.py output/shards/shard_NNN.json output/reads_shards/reads_NNN.jsonl < your_batch.json`
  `idx` is the call's position inside the shard file (0-based, as printed by show.py as #idx). The saver rejects any record whose quote is not an EXACT substring of one transcript turn (copy the farmer's romanized/original words exactly as printed, do not translate inside "quote"). Fix and re-save rejected ones. Read in chunks of about 10 calls, save each chunk right away.
- Scratch files: put them in the scratchpad directory you were given, never in the project.

## Record (one per call, every call in your range, none skipped)
{"idx": int, "lang": "Hindi|Marathi|Gujarati|Telugu|Kannada|other", "kind": ..., "place": "state or area if said or clear, else 'not stated'",
 "crops": [["crop", "stage or situation in a few words, or '—'"]],
 "problems": [{"crop": "...", "type": ..., "text": "plain English, one line", "quote": "exact farmer words"}],
 "stress": [{"theme": ..., "text": "plain English", "quote": "exact farmer words"}],
 "asked": [{"product": "what the FARMER raised themselves, product or type", "note": "what they asked", "quote": "exact farmer words"}],
 "pitched": ["every product, offer or scheme the AGENT suggested"],
 "offers": ["offers/schemes mentioned, with detail"],
 "outcome": ..., "blocker": "why it did not sell, in plain English, or null",
 "summary": "2-3 plain English sentences", "quote": "one telling exact line (farmer if possible)", "quote_en": "its English meaning"}

## Allowed values (the saver REJECTS anything else)
kind (what sort of call it was, decide first):
- sales_pitch = the agent called the farmer (usually OUTBOUND) to sell, push an offer/scheme, or ask about crops as part of a sales campaign. A friendly "how is the crop, what are you sowing" check-in inside a sales campaign is STILL sales_pitch. Most outbound calls are this.
- inbound_query = the farmer called to ask something (product, price, advice, availability)
- complaint = the farmer is complaining (product failed, order wrong, delivery bad)
- order_followup = call about an existing order (status, payment, confirm) ; order_confirmation = agent confirming a new order ; inbound_order_change = farmer wants to edit/cancel/change an order ; delivery_followup = delivery status/time
- advisory = only crop advice, nothing sold or pitched
- b2b_dealer = the other person is a shop owner / dealer / distributor buying to resell
- no_conversation = nobody talks, only IVR/hold/silence/hello-hello. other = anything else.
outcome (how the call ended; pick the ONE best, using this order of tests):
1. not_a_farmer if kind is b2b_dealer.  2. no_conversation / unclear if you cannot tell what happened (noisy or empty).
3. sold_in_call = farmer agrees to buy / an order is placed or confirmed on the call.
4. unresolved_complaint = a complaint call that ends without a fix.
5. lost_blocker = farmer wanted to buy but delivery to the village, credit, minimum order, payment or technical problem stopped it. no_sale_stock_gap = farmer wanted something we do not have or is out of stock. objection_price = farmer's main reason for not buying is price (costly, cheaper elsewhere, wants discount).
6. leaning_yes = farmer showed clear buying intent but did not order yet (will order tomorrow, send details, will take it).
7. will_call_back = farmer neither agreed nor refused: "I will think", "ask family", "call later", "see later", "tell you later". Includes undecided.
8. no_interest = farmer declines or it does not apply: not needed, has own seed, not growing it, no water, no money now, bought elsewhere, busy, "no".
9. no_sale_advisory = the call was advice/information/follow-up and no sale was attempted.
Do NOT use any other outcome. In particular do not use "no_sale", "undecided", "no_sale_short_call", "no_sale_followup" (they are not allowed). A short call where the farmer just says no or hangs up is no_interest.
problem type: water_shortage | excess_rain | seed_quality | low_yield | stock | disease | pest | weed | nutrition | input_quality | delivery | promise_not_kept | other
stress theme: money | trust | water | weather | market_price | too_many_calls | labour
"blocker" = one plain-English line on why it did not sell (null if sold).

## Tie-break rules (from the calibration test; follow them)
- no_interest ONLY if the farmer himself did not want it. If the farmer wanted to buy and something stopped it (delivery, credit, minimum order, payment, wrong channel such as online vs store), it is lost_blocker. If the thing he wanted is not available or "will tell later", it is no_sale_stock_gap.
- A farmer who wants to cancel or change an order: kind inbound_order_change, outcome no_sale_advisory (nothing to sell) unless he buys something.
- An agent call about a past, returned or missing order: kind order_followup (or complaint if the farmer is upset).
- A farmer's own follow-up question about an offer or product the agent pitched (lucky-draw date, price, size) IS an ask: put it in "asked". Only a bare "yes/no/ok" reply is not.
- A crop counts only if the farmer says he grows or will sow it, or confirms the agent's mention. A crop only the agent names, which the farmer ignores, is left out.
- place: write a state/area only if it is said or clear from place names. Never infer it from language alone; otherwise "not stated".
- objection_price needs the farmer to say price/cost/cheaper-elsewhere is the reason. Otherwise will_call_back or no_interest.

## More tie-breaks (from earlier readers)
- A call cut off mid-way with too little to judge: unclear. Wrong number, relay or delivery-staff calls: kind other, outcome unclear.
- An existing-order call where the village is not serviceable: lost_blocker. Order_followup / delivery_followup calls where nothing is sold: no_sale_advisory.
- An agent call that only asks about crops and pitches nothing: sales_pitch, then no_interest or will_call_back by how it ends.
- Cancelling an order because delivery is slow: no_sale_advisory, with the delivery reason in blocker. A farmer who wants the product but has no money: lost_blocker.
- sold_in_call only if the farmer clearly agrees on the call (an order on record alone is not enough).
- Scratch files: other readers run at the same time and share the scratchpad. Put ALL temp files in your own subfolder named after your shard (for example s_2026-10-05_02) inside the scratchpad directory, never at its top level.

## Rules
- Everything must be grounded in the transcript. Never guess a crop, product or variety that is not said.
- Brand names are often heard wrongly by the transcriber ("Stellar" = Stelar, "Sanchar" = Sanchaar, "3221" = Agrostar 3221 wheat). Write the product as the real AgroStar name when clear; otherwise write what was said.
- "asked" = the farmer raised it. "pitched" = the agent raised it. Do not mix them. A farmer replying to a pitch is not an ask.
- Reassurance phrases from agents ("100 percent", "no problem") are normal talk, not claims.
- Be thorough on crops: list EVERY crop the farmer mentions (wheat, mustard, paddy, cotton, soybean, gram, onion, vegetables, fruit, anything), each with its stage.
- Problems and stress only when the farmer actually says them. Quote them.
- Lucky draw / gifts / referral are offers: put them in pitched AND offers.
- Plain, simple English in all text fields.
- Do every call in your range. A very short or empty call still gets a record (kind no_conversation, outcome no_conversation).
