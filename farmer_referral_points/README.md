# Farmer referral points: file index

How many Farmer A got the 100-point referral reward, how many farmers they referred, how much they used, and the
revenue and product groups of the orders where they used it.

| File | What it is |
|---|---|
| `CLAUDE.md` | Short rule sheet: tables, traps, caveats |
| `sql/01_farmer_a_points_earned_used.sql` | One row per Farmer A: referred, earned, used, left |
| `sql/02_revenue_by_product_group.sql` | Revenue by product group for the orders where the points were used |

## Result: December 2026 (data to 23 Dec, about 2:30 PM IST)

| Metric | Value |
|---|---|
| Farmer A who got the reward | 270 |
| Farmer B referred | 802 |
| Points given / used / left | 80,200 / 16,667 (21%) / 63,533 |
| Farmer A who used any points | 37 (14%) |
| Orders where the points were used | 45 |
| Revenue from those orders | Rs 2,55,791 (Rs 2,47,298 delivered) |

- First reward was on 10 Dec, all from one campaign (ID 703, source `APPUP`). So this is about 2 weeks of data.
- 15,250 points were used through Scan & Earn at partner stores and 1,417 on purchase orders.
- Points were valid for 45 days, so usage can still go up.
- Top product groups: BHUMIKA Rs 64,171 (25.1%), HOTSURE Rs 47,912 (18.7%), RESEARCH WHEAT PL Rs 34,503 (13.5%).
- By category: Crop Nutrition 43.9%, Crop Protection 34.9%, Field Crops 16.8%, Water Soluble Fertilizers 2.6%,
  others 1.9%.

No farmer-level data is stored in this folder. Do not add any.
