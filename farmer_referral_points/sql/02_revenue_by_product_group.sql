-- Revenue from the orders where Farmer A used the 100-point referral rewards, by product group.
-- Revenue = SUM(order item total_price), which is after the points discount.
-- To change the month, edit BOTH date filters (rewards, and the start date in txn).
-- Checked 2026-12-23 about 14:43 IST: 45 orders, 37 farmers, Rs 2,55,791, tied to the same 16,667 points.
-- Scan: about 6 GB (sku_product_group_mapping is a heavy view), can take over 20 seconds.
WITH rewards AS (  -- one row per 100-point reward to Farmer A
  SELECT t.referee_farmer_id AS farmer_a_id,   -- Farmer A (referrer)
         t.referred_farmer_id AS farmer_b_id,  -- Farmer B (new farmer)
         c.metadata_id, c.amount AS points
  FROM `agrostar-data.prod_db.referral_refereefarmertransaction` r
  JOIN `agrostar-data.prod_db.referral_referraltransaction` t
    ON t.id = r.referral_transaction_id
  JOIN `agrostar-data.prod_db.wallet_cashbackcredittransaction` c
    ON CAST(c.id AS STRING) = r.payment_transaction_id
  WHERE r.order_status = 'ON_REFERRAL_BENEFIT'
    AND r.benefit_type = 'AGROSTARPOINTS'
    AND r.benefit_value = '100'
    AND r.created_on >= '2026-12-01' AND r.created_on < '2027-01-01'   -- change the month here
    AND c.cancelled = 0
),
txn AS (
  SELECT * FROM `agrostar-data.prod_db.wallet_cashbacktransaction`
  WHERE created_on >= '2026-12-01'
),
balance AS (  -- balance carried forward after part use or order cancellation
  SELECT cashback_parent_transaction_id AS parent_id, SUM(amount) AS amount
  FROM txn
  WHERE cashback_parent_transaction_id IS NOT NULL
  GROUP BY 1
),
orders AS (  -- orders where these points were used; cancelled orders net to zero and drop out
  SELECT CAST(REGEXP_EXTRACT(d.transaction_debit_description, r'order (\d+)') AS INT64) AS order_id,
         ANY_VALUE(rw.farmer_a_id) AS farmer_a_id,
         SUM(p.amount - IFNULL(b.amount, 0)) AS referral_points_used
  FROM rewards rw
  JOIN txn p ON p.metadata_id = rw.metadata_id AND p.used = 1
  LEFT JOIN balance b ON b.parent_id = p.id
  JOIN `agrostar-data.prod_db.wallet_cashbackdebittransaction` d
    ON d.id = p.cashback_debit_transaction_id
  GROUP BY 1
  HAVING referral_points_used > 0
)
SELECT IFNULL(m.product_group, 'Not mapped') AS product_group,
       COUNT(DISTINCT o.order_id) AS orders,
       COUNT(DISTINCT o.farmer_a_id) AS farmers,
       SUM(i.quantity) AS qty,
       ROUND(SUM(i.total_price)) AS revenue
FROM orders o
JOIN `agrostar-data.prod_db_views.order_management_order` so   -- add so.status = 'DELIVERED' for delivered only
  ON so.sales_order_id = o.order_id
JOIN `agrostar-data.prod_db_views.order_management_orderitem` i
  ON i.order_id = o.order_id
LEFT JOIN `agrostar-data.prod_db_views.sku_product_group_mapping` m
  ON m.product_code = i.item_sku
GROUP BY 1
ORDER BY revenue DESC;
