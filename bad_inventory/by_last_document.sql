-- Bad inventory by the last document that moved each barcode into its current REJECT bin
WITH bt AS (
  SELECT location_code, bin_code, ANY_VALUE(bin_type) AS bin_type
  FROM `agrostar-data.pristine_wms_prod_db.bin_mst` GROUP BY 1, 2
),
loc AS (
  SELECT location_id, ANY_VALUE(location_name) AS location_name,
         ANY_VALUE(COALESCE(NULLIF(TRIM(state_name), ''), state)) AS state_raw
  FROM `agrostar-data.pristine_wms_prod_db.location_mst` GROUP BY 1
),
bad AS (
  SELECT s.location_code, s.serial_no, s.bin_code, s.mrp
  FROM `agrostar-data.pristine_wms_prod_db.item_serial_inventory` s
  JOIN bt ON bt.location_code = s.location_code AND bt.bin_code = s.bin_code
  WHERE s.is_used = 0 AND bt.bin_type = 'REJECT'
),
entry AS (  -- latest ledger row that put the serial into its current bin
  SELECT * EXCEPT(rn) FROM (
    SELECT bad.location_code, bad.serial_no, l.document_type, l.document_no, l.crated_on, l.created_by,
           ROW_NUMBER() OVER (PARTITION BY bad.location_code, bad.serial_no ORDER BY l.crated_on DESC, l.ile_no DESC) AS rn
    FROM bad
    JOIN `agrostar-data.pristine_wms_prod_db.item_inventory_ledger` l
      ON l.serial_no = bad.serial_no AND l.location_code = bad.location_code
     AND l.bin_code = bad.bin_code AND l.qty > 0
  ) WHERE rn = 1
)
SELECT
  b.location_code AS facility,
  IFNULL(loc.location_name, b.location_code) AS facility_name,
  IF(REGEXP_CONTAINS(b.location_code, r'^[0-9]+$'), 'COCO store', 'Warehouse (FC)') AS facility_type,
  INITCAP(LOWER(IFNULL(loc.state_raw, 'Unknown'))) AS state,
  CASE
    WHEN e.document_type IS NULL THEN 'No ledger record'
    WHEN e.document_type = 'Expiry Job POST' THEN 'Expiry job (system)'
    WHEN e.document_type = 'RETURN POST' THEN 'Customer return GRN'
    WHEN e.document_type = 'Reclass POST' THEN 'Reclass by FC staff'
    WHEN e.document_type = 'IQC POST' AND STARTS_WITH(e.document_no, 'TGRN') THEN 'Stock transfer receipt QC'
    WHEN e.document_type = 'IQC POST' THEN 'Vendor GRN QC'
    WHEN e.document_type = 'OQC POST REJECT' THEN 'Packing QC reject (OQC)'
    WHEN e.document_type = 'Bin To Bin Reclass' THEN 'Bin-to-bin move'
    WHEN e.document_type = 'Adjustment Post' THEN 'Manual adjustment'
    ELSE e.document_type
  END AS event,
  IFNULL(e.document_type, '(none)') AS wms_document_type,
  IFNULL(e.document_no, '(no ledger record)') AS document_no,
  FORMAT_DATE('%Y-%m-%d', DATE(MAX(e.crated_on), 'Asia/Kolkata')) AS last_moved_on,
  STRING_AGG(DISTINCT e.created_by, ', ' LIMIT 3) AS moved_by,
  COUNT(*) AS barcodes,
  ROUND(SUM(IFNULL(b.mrp, 0))) AS mrp_value
FROM bad b
LEFT JOIN entry e ON e.location_code = b.location_code AND e.serial_no = b.serial_no
LEFT JOIN loc ON loc.location_id = b.location_code
GROUP BY 1, 2, 3, 4, 5, 6, 7
ORDER BY barcodes DESC