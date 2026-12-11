-- Bad inventory: reason for every barcode (serial) currently in a REJECT bin  (v2, 2026-11-23)
-- Grain: one row per live serial in a REJECT bin (pristine_wms_prod_db base tables;
--        pristine_wms_views are access-denied for this account).
-- Method:
--   1. bad   = live serials (is_used = 0) in bins with bin_type = 'REJECT'
--   2. hist  = every ledger row (qty > 0) that moved the serial into a bin, at ANY FC
--   3. each hist row gets a reason from its source document:
--        Expiry Job POST            -> expiry date
--        RETURN POST / IQC POST     -> return_grn_line.reject_reason (grn_no + serial)
--                                      (TGRN* = stock-transfer receipt, lives in return_grn_line, NOT grn_line_serial)
--        IQC POST (vendor GRN)      -> grn_line_serial.rejected_reason
--        Reclass POST               -> reclass_header.reclass_reject_reason
--        Bin To Bin Reclass         -> bin_to_bin_reclass.reclass_to_bin_reject_reason
--        Adjustment Post            -> adjustment_header reason / remark / reject_reason
--        OQC POST REJECT            -> pick_line(+archives).RejectReason
--      codes (code_1 ...) -> rejection_master.rejection_description
--   4. final reason = the latest specific reason since the serial was last in a saleable (PUTPICK) bin.
--      Moves of already-bad stock (REJECT->REJECT reclass, "BAD INVENTORY TRANSFER" between FCs)
--      carry no / a generic reason, so we walk back to the step that actually declared it bad.
-- Cost: ~40 GB per run (ledger scan).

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
      END AS raw
    FROM hist h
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
           h.crated_on AS reason_on, h.created_by AS reason_by,
           ROW_NUMBER() OVER (PARTITION BY e.cur_loc, e.serial_no ORDER BY h.crated_on DESC, h.ile_no DESC) rn
    FROM entry e
    LEFT JOIN last_good g ON g.cur_loc = e.cur_loc AND g.serial_no = e.serial_no
    JOIN hist_r h
      ON h.serial_no = e.serial_no AND NOT h.generic
     AND h.crated_on <= e.crated_on
     AND h.crated_on > IFNULL(g.good_on, TIMESTAMP '1900-01-01')
  ) WHERE rn = 1
)
SELECT
  bad.location_code, bad.item_no, bad.serial_no, bad.box_no, bad.bin_code,
  bad.vendor_lot_no, bad.expiry_date, bad.mrp,
  e.document_type AS last_move_type, e.document_no AS last_move_doc,
  e.crated_on AS moved_to_bad_on, e.created_by AS moved_by,
  t.document_type AS reason_step, t.document_no AS reason_doc, t.reason_loc, t.reason_on, t.reason_by,
  CASE
    WHEN t.reason IS NOT NULL AND t.document_no = e.document_no AND t.reason_loc = e.location_code THEN 'Direct'
    WHEN t.reason IS NOT NULL AND t.reason_loc != bad.location_code THEN 'Traced to origin FC'
    WHEN t.reason IS NOT NULL THEN 'Traced to earlier step'
    WHEN e.reason IS NOT NULL THEN 'Direct (label chosen by FC)'   -- e.g. BAD INVENTORY TRANSFER selected on the move
    WHEN COALESCE(sr.reason, si.reason, sc.reason) IS NOT NULL THEN 'Matched by barcode (no ledger link)'
    WHEN bad.expiry_date < CURRENT_DATE('Asia/Kolkata') THEN 'Inferred from expiry date'
    ELSE 'Not recorded in WMS'
  END AS reason_source,
  COALESCE(t.reason, e.reason, sc.reason, sr.reason, si.reason,
           IF(bad.expiry_date < CURRENT_DATE('Asia/Kolkata'), 'Expired (expiry date passed)', NULL),
           'Not recorded in WMS') AS reason
FROM bad
LEFT JOIN entry  e ON e.cur_loc = bad.location_code AND e.serial_no = bad.serial_no
LEFT JOIN ser_rcl sc ON sc.serial_no = bad.serial_no AND sc.to_bincode = bad.bin_code
LEFT JOIN ser_ret sr ON sr.serial_no = bad.serial_no
LEFT JOIN ser_iqc si ON si.serial_no = bad.serial_no
LEFT JOIN traced t ON t.cur_loc = bad.location_code AND t.serial_no = bad.serial_no
