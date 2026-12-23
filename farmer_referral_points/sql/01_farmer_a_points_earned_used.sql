-- Farmer A (referrer): farmers referred, points earned, used and left. One row per Farmer A.
-- To change the month, edit BOTH date filters (rewards, and the start date in unused).
-- Checked 2026-12-23 about 14:30 IST: 270 Farmer A, 802 Farmer B, 80,200 earned, 16,667 used by 37 farmers.
-- Scan: about 1.5 GB.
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
unused AS (  -- points still not spent from each reward (expired points also count as left)
  SELECT metadata_id, SUM(amount) AS points_left
  FROM `agrostar-data.prod_db.wallet_cashbacktransaction`
  WHERE created_on >= '2026-12-01' AND used = 0 AND cancelled = 0
  GROUP BY metadata_id
)
SELECT farmer_a_id,
       COUNT(DISTINCT farmer_b_id) AS farmers_referred,
       SUM(points) AS points_earned,
       SUM(points - IFNULL(points_left, 0)) AS points_used,
       SUM(IFNULL(points_left, 0)) AS points_left,
       IF(SUM(points - IFNULL(points_left, 0)) > 0, 'Yes', 'No') AS used_any
FROM rewards
LEFT JOIN unused USING (metadata_id)
GROUP BY farmer_a_id
ORDER BY farmers_referred DESC, farmer_a_id;
