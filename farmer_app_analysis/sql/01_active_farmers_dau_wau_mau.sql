-- Farmer App active users: DAU per day, plus WAU (last 7 days of the window) and MAU (whole window).
-- Active farmer = a farmer with an `app_launched` event that IST day (agreed definition; `sections_shown` undercounts by ~25%).
-- Table is date-pruned on clevertap_time_stamp, so ALWAYS filter it. A 30-day window scans about 37 MB.
-- IST day D starts at (D-1) 18:30 UTC. Window below = 1 to 30 Nov 2026 (IST).
-- Checked 2026-12-02: avg DAU 44,798 (min 41,562, max 49,129), WAU 24-30 Nov 124,015, MAU 253,451.
WITH opens AS (
  SELECT DISTINCT DATE(clevertap_time_stamp, 'Asia/Kolkata') AS day,
         SAFE_CAST(farmer_id AS INT64) AS farmer_id               -- farmer_id is a STRING in the live table
  FROM `agrostar-data.clevertap_views.app_launched`
  WHERE clevertap_time_stamp >= TIMESTAMP('2026-10-31 18:30:00+00')
    AND clevertap_time_stamp <  TIMESTAMP('2026-11-30 18:30:00+00')
    AND IFNULL(CAST(farmer_id AS STRING), '') != ''                -- about 2% of opens carry no farmer id (not logged in yet)
),
per_day AS (SELECT day, COUNT(*) AS active_farmers FROM opens GROUP BY day)
SELECT day, active_farmers,
       (SELECT COUNT(DISTINCT farmer_id) FROM opens WHERE day >= DATE '2026-11-24') AS wau_last_7_days,
       (SELECT COUNT(DISTINCT farmer_id) FROM opens) AS mau_whole_window
FROM per_day
ORDER BY day;
