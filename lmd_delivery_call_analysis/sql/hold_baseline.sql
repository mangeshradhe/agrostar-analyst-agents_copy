-- Baseline for hold / return / TAT / pickup time, ALL packages created in the window (not just called orders).
-- Flow: created -> verified_by_ops -> package_manifest_created -> in_transit -> verified (= pickup) -> delivered.
-- Hold "pre-pickup" = hold event before the package's first 'verified'; "post-pickup" = after it.
WITH pk AS (
  SELECT code AS package_id, order_id, delivery_status AS current_status
  FROM `agrostar-data.prod_db_views.delivery_shippingpackage`
  WHERE updated_on >= TIMESTAMP('2026-08-01')
),
h AS (
  SELECT h.package_id, h.delivery_status AS s, h.created_on AS t
  FROM `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory` h
  JOIN pk USING (package_id)
),
first_t AS (
  SELECT package_id,
    MIN(IF(s='created', t, NULL)) AS t_created,
    MIN(IF(s='in_transit', t, NULL)) AS t_in_transit,
    MIN(IF(s='verified', t, NULL)) AS t_verified,
    MIN(IF(s='delivered', t, NULL)) AS t_delivered
  FROM h GROUP BY package_id
)
SELECT
  pk.package_id, pk.order_id, pk.current_status,
  f.t_created, f.t_in_transit, f.t_verified, f.t_delivered,
  COUNTIF(h.s IN ('hold','hold_by_saathi') AND (f.t_verified IS NULL OR h.t < f.t_verified)) AS holds_pre_pickup,
  COUNTIF(h.s IN ('hold','hold_by_saathi') AND f.t_verified IS NOT NULL AND h.t >= f.t_verified) AS holds_post_pickup,
  COUNTIF(h.s='cancellation_requested') AS cancel_req,
  COUNTIF(h.s IN ('return_requested','process_for_return','return_manifest_created','return_in_transit','returned','returned_by_lmd')) AS return_events
FROM pk JOIN first_t f USING (package_id) JOIN h USING (package_id)
GROUP BY 1,2,3,4,5,6,7
