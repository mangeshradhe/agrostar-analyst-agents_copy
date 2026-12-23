-- Credit limit changes applied through the system framework (Jira C30-8295). One row per approval.
-- Each approval writes one wallet row per credit line, so count reference_id, not rows.
-- Checked 2026-12-23 10:21 IST: 4 approvals, 4 partners, all increases, Rs 3,70,000 in total.
SELECT DATE(created_on) AS change_date,          -- created_on is already IST
       reference_id,                             -- Mongo creditLimitChange record id
       wallet_user_id,
       COUNT(*) AS credit_lines,
       SUM(IF(transaction_type = 1, amount, -amount)) AS net_change   -- 1 = increase, 0 = decrease
FROM `agrostar-data.prod_db_views.wallet_creditwallettransaction`
WHERE created_on >= '2026-12-16'                 -- framework code merged on 16 Dec 2026
  AND description = 'Credit Limit changes applied as per the framework.'
GROUP BY 1, 2, 3
ORDER BY change_date;
