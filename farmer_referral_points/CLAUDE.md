# Farmer referral points (Farmer A refers Farmer B)

Farmer A refers Farmer B on the Farmer App and gets 100 AgroStar points. Source: BigQuery `agrostar-data`.

## Query rules
- **Naming trap:** in the tables, "referee" = Farmer A (referrer) and "referred" = Farmer B (new farmer).
- Farmer A's reward: `prod_db.referral_refereefarmertransaction`, `order_status = 'ON_REFERRAL_BENEFIT'`,
  `benefit_value = '100'`.
- **Do not count by the wallet text** "On Referral addition reward". Farmer B's credit has the same text.
- Reward to wallet: `payment_transaction_id` = `wallet_cashbackcredittransaction.id` (cast to STRING).
- Points used = credit amount minus unused rows (`used = 0`) in `wallet_cashbacktransaction` with the same
  `metadata_id`. Part use or a cancelled order creates a child row with the balance.
- Points to order: read the order id from `transaction_debit_description`. In the Dec 2026 check, the order's
  own `cashback_debit_transaction_id` and the debit metadata join did not work.
- The referral tables are in `prod_db`; `referral_refereefarmertransaction` has no `prod_db_views` copy.
- `created_on` is already IST. Do not convert it.

## Caveats
- Revenue is the full value of orders where the points were used. It does not prove the points caused the sale.
- Many of those orders also used other AgroStar points.
- A referral here is a recorded referral, not the app download itself.
- Not the same as Referral Forever (commission on Farmer B's orders).

## File map
- `README.md`: file index and dated results.
- `sql/01_farmer_a_points_earned_used.sql`, `sql/02_revenue_by_product_group.sql`.

## Open commitments
- Re-run after 31 Dec 2026 for the full month. Current numbers stop at 23 Dec.
