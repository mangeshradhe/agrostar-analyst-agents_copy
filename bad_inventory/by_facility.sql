-- Bad inventory by facility: live serials (is_used = 0) in REJECT bins
WITH bt AS (
  SELECT location_code, bin_code, ANY_VALUE(bin_type) AS bin_type
  FROM `agrostar-data.pristine_wms_prod_db.bin_mst` GROUP BY 1, 2
),
loc AS (
  SELECT location_id, ANY_VALUE(location_name) AS location_name,
         ANY_VALUE(COALESCE(NULLIF(TRIM(state_name), ''), state)) AS state_raw
  FROM `agrostar-data.pristine_wms_prod_db.location_mst` GROUP BY 1
)
SELECT
  s.location_code AS facility,
  IFNULL(loc.location_name, s.location_code) AS facility_name,
  IF(REGEXP_CONTAINS(s.location_code, r'^[0-9]+$'), 'COCO store', 'Warehouse (FC)') AS facility_type,
  INITCAP(LOWER(IFNULL(loc.state_raw, 'Unknown'))) AS state,
  COUNT(*) AS barcodes,
  COUNT(DISTINCT s.item_no) AS skus,
  ROUND(SUM(IFNULL(s.mrp, 0))) AS mrp_value
FROM `agrostar-data.pristine_wms_prod_db.item_serial_inventory` s
JOIN bt ON bt.location_code = s.location_code AND bt.bin_code = s.bin_code
LEFT JOIN loc ON loc.location_id = s.location_code
WHERE s.is_used = 0 AND bt.bin_type = 'REJECT'
GROUP BY 1, 2, 3, 4
ORDER BY barcodes DESC