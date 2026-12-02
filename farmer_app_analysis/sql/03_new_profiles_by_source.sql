-- New farmer profiles per IST day, split by how the profile was created, with a check against app events.
-- creation_source prefix: APPxx = created in the Farmer App, CSRxx = created by the call centre, B2Bxx = Saathi partner.
-- (xx = state code, e.g. APPMH.) The last column counts profiles that also have an app install or registration event.
-- Scans about 0.3 GB for 3 days (csr_farmer is the big part). Window below = 28 to 30 Nov 2026 (IST).
-- Checked 2026-12-02: App 592 / 592 / 636 per day (450 / 451 / 462 with an app event), Call centre 249 / 193 / 262,
--   B2B 45 / 47 / 37. Call-centre and B2B profiles had no app event, so the prefix can be trusted by itself.
-- October 2026 full month (earlier run): 28,008 new profiles = App 18,105 (65%), Call centre 8,648 (31%), B2B 1,255 (4%).
WITH new_profiles AS (
  SELECT farmer_id, DATE(created_on, 'Asia/Kolkata') AS day,
    CASE WHEN REGEXP_CONTAINS(IFNULL(creation_source, ''), r'^APP') THEN 'App'
         WHEN REGEXP_CONTAINS(IFNULL(creation_source, ''), r'^CSR') THEN 'Call centre'
         WHEN REGEXP_CONTAINS(IFNULL(creation_source, ''), r'^B2B') THEN 'B2B (Saathi)'
         ELSE 'Other' END AS created_via
  FROM `agrostar-data.prod_db_views.csr_farmer`
  WHERE created_on >= TIMESTAMP('2026-11-27 18:30:00+00') AND created_on < TIMESTAMP('2026-11-30 18:30:00+00')
  QUALIFY ROW_NUMBER() OVER (PARTITION BY farmer_id ORDER BY created_on) = 1
),
app_event AS (   -- one day of margin each side: the install is usually under an hour before the profile
  SELECT DISTINCT SAFE_CAST(farmer_id AS INT64) AS farmer_id FROM `agrostar-data.clevertap_views.app_installed_log`
  WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-26 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
  UNION DISTINCT
  SELECT DISTINCT SAFE_CAST(farmer_id AS INT64) FROM `agrostar-data.clevertap_views.registration_successful`
  WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-26 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
)
SELECT n.day, n.created_via, COUNT(*) AS new_profiles, COUNTIF(a.farmer_id IS NOT NULL) AS with_app_install_or_registration_event
FROM new_profiles n LEFT JOIN app_event a USING (farmer_id)
GROUP BY 1, 2
ORDER BY 1, 3 DESC;
