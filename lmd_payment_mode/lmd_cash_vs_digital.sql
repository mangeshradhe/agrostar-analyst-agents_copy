-- LMD-delivered B2C orders: cash vs digital (payment link / QR) collection, by LMD partner group (LP / FO)
-- Scope: packages delivered to the farmer AND reconciliation_done; DELIVERED 1 Sep - 24 Nov 2026 (IST), month = delivery month
--   (user, 2026-11-25: count from the date of delivery, not order creation). Delivery time = first 'delivered' status in
--   delivery_shippingpackagestatushistory (created_on is UTC).
-- B2C only: FC orders + STORE-ORDER fulfilled from Saathi stores (pkg code STORE_...) or COCO stores (pkg code CI-...).
-- Excluded: order_type 'COCO' (COCO walk-in: package goes to the store's own franchise, no LMD), B2B credit,
--           IPT / stock transfer / return / offline orders, free-product sub-orders, cash-only B2B orders.
-- Partner group = delivery_franchise.group_id -> delivery_franchisegroup.name of the package's to_franchise_id.
-- Payment mode = delivery_shippingpackage.payment_mode_id (verified against delivery_payment.creation_type):
--   e6c1a71a... = Cash (van / manual deposit) · a5f7b0d5... = UPI payment link · bf54f0fd... = QR
-- Amount collected at the door: Cash / QR = order cod_amount. Payment link = order online_paid_amount
--   (a link payment sets cod_amount to 0 and books the money in online_paid_amount; the link payment is
--   recorded around the delivery time, i.e. collected at the door, not prepaid at checkout).
-- Cash/QR orders with cod_amount = 0 had nothing to collect at the door -> 'Nothing due at door' (left out of the split).
WITH o AS (
  SELECT CAST(unicommerce_id AS STRING) AS uc, sales_order_id, order_type, cod_amount, online_paid_amount, grand_total
  FROM `agrostar-data.prod_db_views.order_management_order`
  WHERE DATE(created_on) BETWEEN '2026-06-01' AND '2026-11-24'
    AND COALESCE(order_type, '') IN ('', 'Regular', 'STORE-ORDER')
    AND LOWER(COALESCE(initiating_source, '')) NOT LIKE 'b2b%'
),
dlv AS (
  SELECT package_id, MIN(created_on) AS delivered_at
  FROM `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory`
  WHERE delivery_status = 'delivered' AND DATE(created_on) BETWEEN '2026-08-31' AND '2026-11-25'
  GROUP BY package_id
),
pk AS (
  SELECT o.uc, o.sales_order_id, o.cod_amount, o.online_paid_amount,
    DATE_TRUNC(DATE(d.delivered_at, 'Asia/Kolkata'), MONTH) AS month, d.delivered_at,
    CASE WHEN o.order_type <> 'STORE-ORDER' THEN 'FC'
         WHEN STARTS_WITH(p.code, 'CI-') THEN 'COCO store'
         ELSE 'Saathi store' END AS fulfilled_from,
    g.name AS partner_group,
    CASE p.payment_mode_id
      WHEN 'e6c1a71a-bf56-4497-9016-9b39bc6aa1e2' THEN 'Cash'
      WHEN 'a5f7b0d5-4e36-4dbd-b691-74a62832f150' THEN 'Payment link'
      WHEN 'bf54f0fd-6aa9-43f4-90e8-28c8820f3eba' THEN 'QR'
      ELSE 'Unknown' END AS mode
  FROM `agrostar-data.prod_db_views.delivery_shippingpackage` p
  JOIN o ON o.uc = p.order_id
  JOIN dlv d ON d.package_id = p.code
  LEFT JOIN `agrostar-data.prod_db_views.delivery_franchise` f ON f.id = p.to_franchise_id
  LEFT JOIN `agrostar-data.prod_db_views.delivery_franchisegroup` g ON g.id = f.group_id
  WHERE DATE(p.order_placed_date) BETWEEN '2026-06-01' AND '2026-11-24'
    AND DATE(d.delivered_at, 'Asia/Kolkata') BETWEEN '2026-09-01' AND '2026-11-24'
    AND p.delivery_status = 'delivered'
    AND p.reconciliation_status = 'reconciliation_done'
)
-- one row per order (multi-package orders counted once; mixed modes kept visible)
SELECT uc, sales_order_id, MIN(month) AS month, MIN(delivered_at) AS delivered_at, ANY_VALUE(fulfilled_from) AS fulfilled_from,
  IF(COUNT(DISTINCT partner_group) > 1, 'Mixed', ANY_VALUE(partner_group)) AS partner_group,
  CASE WHEN COUNT(DISTINCT mode) > 1 THEN 'Mixed'
       WHEN ANY_VALUE(mode) <> 'Payment link' AND ANY_VALUE(cod_amount) = 0 THEN 'Nothing due at door'
       ELSE ANY_VALUE(mode) END AS mode,
  IF(ANY_VALUE(mode) = 'Payment link' AND COUNT(DISTINCT mode) = 1, ANY_VALUE(online_paid_amount), ANY_VALUE(cod_amount)) AS amount_collected,
  COUNT(*) AS packages
FROM pk
GROUP BY uc, sales_order_id
