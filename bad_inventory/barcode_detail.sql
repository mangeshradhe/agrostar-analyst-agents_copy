-- Bad inventory: ONE ROW PER BAD BARCODE with location, item, last event, process and reason.
-- Built from by_reason.sql (same CTEs and walk-back logic); only the final SELECT differs.
-- Same walk-back logic as ../bad_inventory_barcode_reason.sql (v2): latest specific reason since the
-- barcode was last in a saleable bin, across FCs; fallbacks: barcode match, expiry date. ~41 GB.
WITH bt AS (
  SELECT location_code, bin_code, ANY_VALUE(bin_type) bin_type
  FROM `agrostar-data.pristine_wms_prod_db.bin_mst` GROUP BY 1, 2
),
bad AS (
  SELECT s.location_code, s.serial_no, s.item_no, s.bin_code, s.box_no,
         s.vendor_lot_no, s.expiry_date, s.mrp
  FROM `agrostar-data.pristine_wms_prod_db.item_serial_inventory` s
  JOIN bt ON bt.bin_code = s.bin_code AND bt.location_code = s.location_code
  WHERE s.is_used = 0 AND bt.bin_type = 'REJECT'
),
hist AS (   -- every inbound-to-bin ledger row for these serials, any FC
  SELECT l.serial_no, l.location_code, l.bin_code, IFNULL(bt.bin_type, '?') bin_type,
         l.document_type, l.document_no, l.crated_on, l.ile_no, l.created_by
  FROM `agrostar-data.pristine_wms_prod_db.item_inventory_ledger` l
  JOIN (SELECT DISTINCT serial_no FROM bad) b USING (serial_no)
  LEFT JOIN bt ON bt.location_code = l.location_code AND bt.bin_code = l.bin_code
  WHERE l.qty > 0
),
-- source-document reasons, one row per key
retg AS (
  SELECT grn_no, serial_no, ANY_VALUE(reject_reason) reason
  FROM `agrostar-data.pristine_wms_prod_db.return_grn_line`
  WHERE IFNULL(reject_reason, '') != '' GROUP BY 1, 2
),
iqc AS (
  SELECT grn_no, serial_no, ANY_VALUE(rejected_reason) reason
  FROM `agrostar-data.pristine_wms_prod_db.grn_line_serial`
  WHERE IFNULL(rejected_reason, '') != '' GROUP BY 1, 2
),
rcl AS (
  SELECT reclass_no, ANY_VALUE(NULLIF(reclass_reject_reason, '')) reason
  FROM `agrostar-data.pristine_wms_prod_db.reclass_header` GROUP BY 1
),
b2b AS (
  SELECT document_no, ANY_VALUE(NULLIF(reclass_to_bin_reject_reason, '')) reason
  FROM `agrostar-data.pristine_wms_prod_db.bin_to_bin_reclass` GROUP BY 1
),
adj AS (
  SELECT adjustment_no,
         ANY_VALUE(NULLIF(TRIM(CONCAT(IFNULL(create_reason, ''),
             IF(IFNULL(create_remark, '') != '', CONCAT(' | ', create_remark), ''),
             IF(IFNULL(reject_reason, '') != '', CONCAT(' | ', reject_reason), ''))), '')) reason
  FROM `agrostar-data.pristine_wms_prod_db.adjustment_header` GROUP BY 1
),
pk AS (
  SELECT pick_no, location_code, serial, RejectReason FROM `agrostar-data.pristine_wms_prod_db.pick_line` WHERE IFNULL(RejectReason, '') != ''
  UNION ALL
  SELECT pick_no, location_code, serial, RejectReason FROM `agrostar-data.pristine_wms_prod_db.pick_line_arc` WHERE IFNULL(RejectReason, '') != ''
  UNION ALL
  SELECT pick_no, location_code, serial, RejectReason FROM `agrostar-data.pristine_wms_prod_db.pick_line_arc_main` WHERE IFNULL(RejectReason, '') != ''
),
oqc AS (      -- OQC reject reason on the serial itself
  SELECT location_code, serial, ANY_VALUE(RejectReason) reason FROM pk GROUP BY 1, 2
),
oqc_doc AS (  -- fallback: reject reason recorded on the same pick document
  SELECT pick_no, ANY_VALUE(RejectReason) reason FROM pk GROUP BY 1
),
-- direct-by-serial fallbacks for serials with no ledger trail
ser_ret AS (
  SELECT serial_no, ARRAY_AGG(reject_reason ORDER BY scan_on DESC LIMIT 1)[OFFSET(0)] reason
  FROM `agrostar-data.pristine_wms_prod_db.return_grn_line`
  WHERE IFNULL(reject_reason, '') NOT IN ('', 'GOOD') AND bad_qty > 0 GROUP BY 1
),
ser_iqc AS (
  SELECT serial_no, ARRAY_AGG(rejected_reason ORDER BY rejected_on DESC LIMIT 1)[OFFSET(0)] reason
  FROM `agrostar-data.pristine_wms_prod_db.grn_line_serial`
  WHERE IFNULL(rejected_reason, '') != '' GROUP BY 1
),
ser_rcl AS (
  SELECT ls.serial_no, ls.to_bincode, ARRAY_AGG(r.reclass_reject_reason ORDER BY ls.scan_on DESC LIMIT 1)[OFFSET(0)] reason
  FROM `agrostar-data.pristine_wms_prod_db.reclass_lines_serial` ls
  JOIN `agrostar-data.pristine_wms_prod_db.reclass_header` r USING (reclass_no)
  WHERE IFNULL(r.reclass_reject_reason, '') != '' GROUP BY 1, 2
),
rm AS (
  SELECT rejection_code, ANY_VALUE(rejection_description) descr
  FROM `agrostar-data.pristine_wms_prod_db.rejection_master` GROUP BY 1
),
rgh AS (     -- return-GRN type: RTO / CR (B2C), B2B Return, TO (stock transfer receipt)
  SELECT grn_no, ANY_VALUE(return_type) AS return_type
  FROM `agrostar-data.pristine_wms_prod_db.return_grn_header` GROUP BY 1
),
hist_r AS (   -- hist rows with their reason
  SELECT h.*,
    COALESCE(rm.descr, raw) AS reason,
    -- generic = a movement label, not a root cause; walk back past it if an earlier specific reason exists
    (UPPER(TRIM(IFNULL(COALESCE(rm.descr, raw), ''))) IN ('', 'GOOD')
     OR REGEXP_CONTAINS(UPPER(IFNULL(COALESCE(rm.descr, raw), '')), r'^(BAD INVENTORY TRANSFER[ |]*)+$')) AS generic
  FROM (
    SELECT h.*,
      CASE h.document_type
        WHEN 'Expiry Job POST'    THEN 'Expired (system expiry job)'
        WHEN 'RETURN POST'        THEN retg.reason
        WHEN 'IQC POST'           THEN COALESCE(retg.reason, iqc.reason)
        WHEN 'Reclass POST'       THEN rcl.reason
        WHEN 'Bin To Bin Reclass' THEN b2b.reason
        WHEN 'Adjustment Post'    THEN adj.reason
        WHEN 'OQC POST REJECT'    THEN COALESCE(oqc.reason, oqc_doc.reason)
      END AS raw,
      rgh.return_type AS grn_type
    FROM hist h
    LEFT JOIN rgh ON h.document_type IN ('RETURN POST', 'IQC POST') AND rgh.grn_no = h.document_no
    LEFT JOIN retg ON h.document_type IN ('RETURN POST', 'IQC POST') AND retg.grn_no = h.document_no AND retg.serial_no = h.serial_no
    LEFT JOIN iqc  ON h.document_type = 'IQC POST'           AND iqc.grn_no = h.document_no AND iqc.serial_no = h.serial_no
    LEFT JOIN rcl  ON h.document_type = 'Reclass POST'       AND rcl.reclass_no = h.document_no
    LEFT JOIN b2b  ON h.document_type = 'Bin To Bin Reclass' AND b2b.document_no = h.document_no
    LEFT JOIN adj  ON h.document_type = 'Adjustment Post'    AND adj.adjustment_no = h.document_no
    LEFT JOIN oqc  ON h.document_type = 'OQC POST REJECT'    AND oqc.serial = h.serial_no AND oqc.location_code = h.location_code
    LEFT JOIN oqc_doc ON h.document_type = 'OQC POST REJECT' AND oqc_doc.pick_no = h.document_no
  ) h
  LEFT JOIN rm ON rm.rejection_code = h.raw
),
entry AS (    -- the move into the current REJECT bin
  SELECT * EXCEPT(rn) FROM (
    SELECT bad.location_code AS cur_loc, h.*,
           ROW_NUMBER() OVER (PARTITION BY bad.location_code, bad.serial_no ORDER BY h.crated_on DESC, h.ile_no DESC) rn
    FROM bad JOIN hist_r h
      ON h.serial_no = bad.serial_no AND h.location_code = bad.location_code AND h.bin_code = bad.bin_code
  ) WHERE rn = 1
),
last_good AS ( -- last time the serial entered a saleable bin before the current entry
  SELECT e.cur_loc, e.serial_no, MAX(h.crated_on) good_on
  FROM entry e JOIN hist_r h
    ON h.serial_no = e.serial_no AND h.bin_type = 'PUTPICK' AND h.crated_on < e.crated_on
  GROUP BY 1, 2
),
traced AS (   -- latest specific reason in the bad streak (between last_good and the current entry)
  SELECT * EXCEPT(rn) FROM (
    SELECT e.cur_loc, e.serial_no, h.reason, h.document_type, h.document_no, h.location_code AS reason_loc,
           h.crated_on AS reason_on, h.created_by AS reason_by, h.grn_type,
           ROW_NUMBER() OVER (PARTITION BY e.cur_loc, e.serial_no ORDER BY h.crated_on DESC, h.ile_no DESC) rn
    FROM entry e
    LEFT JOIN last_good g ON g.cur_loc = e.cur_loc AND g.serial_no = e.serial_no
    JOIN hist_r h
      ON h.serial_no = e.serial_no AND NOT h.generic
     AND h.crated_on <= e.crated_on
     AND h.crated_on > IFNULL(g.good_on, TIMESTAMP '1900-01-01')
  ) WHERE rn = 1
),
arrival AS (  -- how the barcode last arrived at its current FC before going bad
  SELECT * EXCEPT(rn) FROM (
    SELECT e.cur_loc, e.serial_no, h.document_type AS a_type, h.grn_type AS a_grn_type,
           ROW_NUMBER() OVER (PARTITION BY e.cur_loc, e.serial_no ORDER BY h.crated_on DESC, h.ile_no DESC) rn
    FROM entry e JOIN hist_r h
      ON h.serial_no = e.serial_no AND h.location_code = e.cur_loc
     AND h.document_type IN ('IQC POST', 'RETURN POST') AND h.crated_on <= e.crated_on
  ) WHERE rn = 1
),
per_barcode AS (
  SELECT
    bad.location_code AS facility,
    bad.serial_no, bad.item_no, bad.box_no, bad.bin_code, bad.vendor_lot_no, bad.expiry_date,
    e.document_type AS last_doc_type, e.document_no AS last_doc_no, e.crated_on AS moved_on, e.created_by AS last_moved_by,
    CASE WHEN t.reason IS NOT NULL THEN t.document_no WHEN e.reason IS NOT NULL THEN e.document_no END AS reason_doc_no,
    CASE WHEN t.reason IS NOT NULL THEN t.reason_loc  WHEN e.reason IS NOT NULL THEN e.location_code END AS reason_loc,
    CASE WHEN t.reason IS NOT NULL THEN t.reason_on   WHEN e.reason IS NOT NULL THEN e.crated_on END AS reason_on,
    CASE WHEN t.reason IS NOT NULL THEN t.reason_by   WHEN e.reason IS NOT NULL THEN e.created_by END AS reason_by,
    bad.mrp,
    IF(t.reason IS NOT NULL, t.document_type, e.document_type) AS step_type,   -- step that declared it bad
    IF(t.reason IS NOT NULL, t.grn_type, e.grn_type) AS step_grn_type,
    CASE
      WHEN a.a_type IS NULL THEN 'No inward record at this FC'
      WHEN a.a_grn_type = 'TO' THEN 'Stock transfer from another FC'
      WHEN a.a_grn_type = 'B2B Return' THEN 'B2B return GRN'
      WHEN a.a_grn_type IN ('RTO', 'CR') THEN 'B2C return / RTO'
      WHEN a.a_type = 'IQC POST' THEN 'Vendor GRN'
      ELSE 'Other inward'
    END AS arrived_via,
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
    CASE
      WHEN t.reason IS NOT NULL AND t.document_type = 'Expiry Job POST' THEN 'System'
      WHEN t.reason IS NOT NULL THEN 'FC staff'
      WHEN e.reason IS NOT NULL AND e.document_type = 'Expiry Job POST' THEN 'System'
      WHEN e.reason IS NOT NULL THEN 'FC staff'
      WHEN COALESCE(sr.reason, si.reason, sc.reason) IS NOT NULL THEN 'FC staff'
      WHEN DATE(bad.expiry_date) < CURRENT_DATE('Asia/Kolkata') THEN 'Inferred (expiry date passed)'
      ELSE 'Not recorded'
    END AS selected_by,
    CASE
      WHEN t.reason IS NOT NULL AND t.document_no = e.document_no AND t.reason_loc = e.location_code THEN 'On the move to bad'
      WHEN t.reason IS NOT NULL AND t.reason_loc != bad.location_code THEN 'Traced to origin FC'
      WHEN t.reason IS NOT NULL THEN 'Traced to earlier step'
      WHEN e.reason IS NOT NULL THEN 'On the move to bad'
      WHEN COALESCE(sr.reason, si.reason, sc.reason) IS NOT NULL THEN 'Matched by barcode'
      WHEN DATE(bad.expiry_date) < CURRENT_DATE('Asia/Kolkata') THEN 'Inferred from expiry date'
      ELSE 'Not recorded in WMS'
    END AS found_from,
    COALESCE(t.reason, e.reason, sc.reason, sr.reason, si.reason,
             IF(DATE(bad.expiry_date) < CURRENT_DATE('Asia/Kolkata'), 'Expired (expiry date passed)', NULL),
             'Not recorded in WMS') AS reason_raw
  FROM bad
  LEFT JOIN entry  e ON e.cur_loc = bad.location_code AND e.serial_no = bad.serial_no
  LEFT JOIN ser_rcl sc ON sc.serial_no = bad.serial_no AND sc.to_bincode = bad.bin_code
  LEFT JOIN ser_ret sr ON sr.serial_no = bad.serial_no
  LEFT JOIN ser_iqc si ON si.serial_no = bad.serial_no
  LEFT JOIN traced t ON t.cur_loc = bad.location_code AND t.serial_no = bad.serial_no
  LEFT JOIN arrival a ON a.cur_loc = bad.location_code AND a.serial_no = bad.serial_no
),
loc AS (
  SELECT location_id, ANY_VALUE(location_name) AS location_name,
         ANY_VALUE(COALESCE(NULLIF(TRIM(state_name), ''), state)) AS state_raw
  FROM `agrostar-data.pristine_wms_prod_db.location_mst` GROUP BY 1
),
im AS (
  SELECT item_code, ANY_VALUE(name) AS item_name, ANY_VALUE(category_code) AS category
  FROM `agrostar-data.pristine_wms_prod_db.item_mst` GROUP BY 1
)
SELECT
  INITCAP(LOWER(IFNULL(loc.state_raw, 'Unknown'))) AS state,
  p.facility AS facility_code,
  IFNULL(loc.location_name, p.facility) AS facility_name,
  IF(REGEXP_CONTAINS(p.facility, r'^[0-9]+$'), 'COCO store', 'Warehouse (FC)') AS facility_type,
  p.serial_no AS barcode,
  p.item_no AS sku,
  im.item_name,
  im.category,
  p.box_no,
  p.bin_code AS current_bin,
  p.vendor_lot_no AS lot_no,
  CAST(DATE(p.expiry_date) AS STRING) AS expiry_date,
  p.mrp,
  -- what put it in the REJECT bin last
  p.event AS last_event,
  p.last_doc_type AS last_wms_document_type,
  p.last_doc_no AS last_document_no,
  FORMAT_TIMESTAMP('%Y-%m-%d %H:%M', p.moved_on, 'Asia/Kolkata') AS moved_to_bad_on_ist,
  p.last_moved_by AS moved_to_bad_by,
  -- why it went bad
  CASE
    WHEN step_type IN ('RETURN POST', 'IQC POST') AND step_grn_type = 'TO' THEN 'Stock transfer receipt'
    WHEN step_type IN ('RETURN POST', 'IQC POST') AND step_grn_type = 'B2B Return' THEN 'B2B return GRN'
    WHEN step_type IN ('RETURN POST', 'IQC POST') AND step_grn_type IN ('RTO', 'CR') THEN 'B2C return / RTO GRN'
    WHEN step_type = 'IQC POST' THEN 'Vendor GRN (inward QC)'
    WHEN step_type = 'Expiry Job POST' THEN 'Expiry (system job)'
    WHEN REGEXP_CONTAINS(UPPER(reason_raw), r'BAD INVENTORY TRANSFER|STOCK TRANSFER') THEN 'Stock transfer (label set by FC staff)'
    WHEN step_type = 'OQC POST REJECT' THEN 'Outbound packing QC'
    WHEN step_type IN ('Reclass POST', 'Bin To Bin Reclass', 'Adjustment Post') AND REGEXP_CONTAINS(UPPER(reason_raw), r'EXPIR') THEN 'Expiry (moved by FC staff)'
    WHEN step_type IN ('Reclass POST', 'Bin To Bin Reclass', 'Adjustment Post') THEN 'Inside the FC (damage, audit, other)'
    WHEN selected_by = 'Inferred (expiry date passed)' THEN 'Expiry (date passed, no record)'
    WHEN selected_by = 'FC staff' THEN 'Other (matched by barcode)'
    ELSE 'Not recorded'
  END AS process,
  IF(ARRAY_LENGTH(SPLIT(reason_raw, ' | ')) = 2 AND TRIM(SPLIT(reason_raw, ' | ')[OFFSET(0)]) = TRIM(SPLIT(reason_raw, ' | ')[OFFSET(1)]),
     TRIM(SPLIT(reason_raw, ' | ')[OFFSET(0)]), TRIM(REGEXP_REPLACE(reason_raw, r'\s+', ' '))) AS reason,
  p.selected_by AS reason_selected_by,
  p.found_from AS reason_found_from,
  p.step_type AS reason_wms_document_type,
  p.reason_doc_no AS reason_document_no,
  p.reason_loc AS reason_facility_code,
  FORMAT_TIMESTAMP('%Y-%m-%d %H:%M', p.reason_on, 'Asia/Kolkata') AS reason_on_ist,
  p.reason_by AS reason_entered_by,
  p.arrived_via AS arrived_at_facility_via
FROM per_barcode p
LEFT JOIN loc ON loc.location_id = p.facility
LEFT JOIN im ON im.item_code = p.item_no
ORDER BY state, facility_code, process, reason, barcode
