# Price reading guide (focused read: what price was quoted, what the farmer expected)

You are one of several readers. You READ each transcript yourself, in your own head, and write one JSON record per call.
Do not write regex or keyword code to classify calls. Do not use any call tag or earlier read. Use code only to print calls and to save your records.
This read answers one question: **when price came up, what price did the agent quote, and what price did the farmer expect or say they could get elsewhere?**
Nothing may be guessed or worked out. If a number is not clearly said in the call, leave it null.

## Commands (run from the `b2c_oct_signals/` folder of this repo)
- Print calls:  `/usr/bin/python3 -I scripts/show.py output/price/price_NN.json START END`   (A: = agent, F: = farmer. Speaker labels sometimes flip mid-call: judge who is who from what is said. The farmer is the person with the crops.)
- Save records: write a JSON list to a scratch file, then `/usr/bin/python3 -I scripts/save_price_reads.py output/price/price_NN.json output/price_reads/price_NN.jsonl < your_batch.json`
  (always give the batch with `<`, or the saver waits for input forever). `idx` is the call's position in the shard file (0-based, as printed by show.py as #idx). The saver rejects any record whose quote is not an EXACT substring of one transcript turn: copy the words exactly as printed, do not translate inside "quote". Fix and re-save rejected ones. Read in chunks of about 10 calls and save each chunk right away.
- Scratch files go only in your own private subfolder of the scratchpad you were given, never in the project.

## Record (one per call, every call in your shard, none skipped)
```
{"idx": int,
 "price_talk": "none" | "mentioned" | "discussed",
 "items": [ {
     "product": "real AgroStar product name if clear, else what was said (e.g. 'mustard seed, variety not named')",
     "quoted":  {"amount": number|null, "unit": UNIT|null, "pack": "pack size as said, or null", "quote": "exact AGENT words that give the price, or ''"},
     "expected": {"amount": number|null, "unit": UNIT|null, "quote": "exact FARMER words giving the price he wants or can pay, or ''"} ,
     "other_seller": {"amount": number|null, "unit": UNIT|null, "who": "local shop|another company|market|neighbour|other|null", "quote": "exact FARMER words, or ''"},
     "discount_asked": true|false,
     "agent_response": "no_change|discount_given|offer_pitched|price_check_promised|none",
     "farmer_view": "too_costly|cheaper_elsewhere|wants_discount|accepts|just_asking|unclear" } ],
 "price_is_reason": "main" | "part" | "not",
 "after_price_talk": "bought" | "agreed_later" | "declined" | "undecided" | "unclear",
 "note": "one plain English line on what happened about price, or ''"}
```
`UNIT` is one of: per_kg, per_packet, per_bag, per_piece, per_acre, per_litre, total_order, other.

## Rules (follow exactly)
- `price_talk`: "none" if the transcript has no talk of price, cost or rate at all (then items is []). "mentioned" if price is touched in passing. "discussed" if the farmer reacts to a price or negotiates.
- One entry in `items` per product whose price is talked about. If the agent quotes a combo or whole order, use one item with unit total_order.
- `quoted` = what the AGENT says it costs (a rupee amount said in the call). `expected` = what the FARMER says he wants to pay, or says it should cost. `other_seller` = what the FARMER says another seller charges. These are three different things: do not mix them.
- `amount` is a plain number of rupees as said (convert number words: "do hazar" = 2000, "paanch sau" = 500, "dedh sau" = 150). Only if the words clearly give that number. A garbled or half-heard number is null, and say so in `note`. Never divide, multiply or estimate (do not turn a bag price into a per-kg price). If a range is said, use null and put the range in `note`.
- `pack` is the size the price is for, as said ("1 kg", "5 kg bag", "250 gm"), else null. `unit` must match the pack: if the price is for a 5 kg bag, unit is per_bag and pack is "5 kg".
- Every non-null amount needs its exact quote in the same object. If you cannot find an exact line, the amount is null.
- `discount_asked` is true only if the farmer asks for a discount, a lower rate, or says "kam karo".
- `agent_response`: what the agent did about the price objection: no_change (held the price), discount_given (a lower price or % was agreed), offer_pitched (agent pushed a scheme, gift, lucky draw or pay-later instead of changing price), price_check_promised (agent said they will check or call back with a price), none (price was not contested).
- `farmer_view`: too_costly (says costly or too high), cheaper_elsewhere (says it is cheaper elsewhere), wants_discount, accepts, just_asking (only asked the price), unclear.
- `price_is_reason`: "main" if price is the farmer's main reason for not buying, "part" if it is one of several reasons, "not" if price came up but did not stop the sale (or he bought).
- Reassurance and sales talk ("best rate", "100 percent cheap") are not prices.
- Everything must be grounded in the transcript. Plain, simple English in `note`.
- Do every call in your shard. A call with no price talk still gets a record (price_talk "none", items []).
- Brand names are often heard wrongly by the transcriber; write the real AgroStar name only when clear, otherwise what was said.
