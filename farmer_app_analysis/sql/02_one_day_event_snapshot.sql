-- One IST day of the main Farmer App events: how many events and how many farmers did each thing.
-- Reads top to bottom as a rough funnel: open -> quiz / browse -> product view -> add to bag -> order request.
-- Each event is its own table in clevertap_views; add or remove a UNION ALL block to change the list.
-- Scans about 12 MB for one day. Day below = 1 Dec 2026 (IST).
-- Checked 2026-12-02 (farmers): app_launched 43,007 | sections_shown 32,083 | quiz_option_chosen 24,360 | button_clicked 7,644
--   page_viewed 7,508 | product_viewed 7,455 | registration_successful 1,527 | app_installed_log 1,473 | onboarding_successful 1,432
--   product_added_to_bag 590 | order_request_sent_successfully 166
SELECT 'app_launched' AS event, COUNT(*) AS events, COUNT(DISTINCT NULLIF(CAST(farmer_id AS STRING), '')) AS farmers
FROM `agrostar-data.clevertap_views.app_launched`
WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-30 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
UNION ALL SELECT 'quiz_option_chosen', COUNT(*), COUNT(DISTINCT NULLIF(CAST(farmer_id AS STRING), ''))
FROM `agrostar-data.clevertap_views.quiz_option_chosen`
WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-30 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
UNION ALL SELECT 'product_viewed', COUNT(*), COUNT(DISTINCT NULLIF(CAST(farmer_id AS STRING), ''))
FROM `agrostar-data.clevertap_views.product_viewed`
WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-30 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
UNION ALL SELECT 'product_added_to_bag', COUNT(*), COUNT(DISTINCT NULLIF(CAST(farmer_id AS STRING), ''))
FROM `agrostar-data.clevertap_views.product_added_to_bag`
WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-30 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
UNION ALL SELECT 'order_request_sent_successfully', COUNT(*), COUNT(DISTINCT NULLIF(CAST(farmer_id AS STRING), ''))
FROM `agrostar-data.clevertap_views.order_request_sent_successfully`
WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-30 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
UNION ALL SELECT 'app_installed_log', COUNT(*), COUNT(DISTINCT NULLIF(CAST(farmer_id AS STRING), ''))
FROM `agrostar-data.clevertap_views.app_installed_log`
WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-30 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
UNION ALL SELECT 'registration_successful', COUNT(*), COUNT(DISTINCT NULLIF(CAST(farmer_id AS STRING), ''))
FROM `agrostar-data.clevertap_views.registration_successful`
WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-30 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
UNION ALL SELECT 'onboarding_successful', COUNT(*), COUNT(DISTINCT NULLIF(CAST(farmer_id AS STRING), ''))
FROM `agrostar-data.clevertap_views.onboarding_successful`
WHERE clevertap_time_stamp >= TIMESTAMP('2026-11-30 18:30:00+00') AND clevertap_time_stamp < TIMESTAMP('2026-12-01 18:30:00+00')
ORDER BY farmers DESC;
