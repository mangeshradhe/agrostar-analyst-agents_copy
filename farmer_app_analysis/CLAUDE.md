# Farmer App analysis (B2C app events)

What farmers do in the AgroStar Farmer App, from CleverTap events in BigQuery. Full guide: `/farmer-app`
(`.claude/commands/farmer-app.md`). This file is the short rule sheet.

## Query rules
- Events: `agrostar-data.clevertap_views.<event>`. Not `clevertap_datalake` (access denied for most), not
  `saathi_clevertap_views` (that is the B2B Saathi app).
- Always filter `clevertap_time_stamp`. Days in IST: `DATE(clevertap_time_stamp, 'Asia/Kolkata')`.
- Active farmer = `app_launched` that day.
- `farmer_id` is a STRING on events: `SAFE_CAST(farmer_id AS INT64)`, and drop blanks.
- Saved view schemas are stale. Get real columns with `SELECT * EXCEPT(phone) ... AND 1=0`.
- Dry-run before anything over a few days of a large table (`button_clicked`, `sections_shown`, `page_viewed`).

## Caveats
- `farmer_app_views.app_user` is frozen at 2024-06-16. Use `prod_db_views.csr_farmer` for the farmer base.
- Not every event is exported (about 73% of volume in Sept 2026). Some views are broken
  (`phone_number_entered`).
- An app order request is not an order. Real orders: `order_management_order`, `source` like `APP%`.
- Calls have no farmer id: match the last 10 digits of all three mobiles (`replica_prod_db_views.csr_farmer`).
- Remove Saathi partners from farmer metrics (`galaxy_views.institution.reference_customer_id`).

## File map
- `README.md`: file index.
- `sql/01_active_farmers_dau_wau_mau.sql`, `sql/02_one_day_event_snapshot.sql`, `sql/03_new_profiles_by_source.sql`.

## Open commitments
- No retention, journey or UTM queries here yet. They exist in `signal-engine/user_behaviour_dashboard/` but read
  `clevertap_datalake`. Port them to `clevertap_views` when someone needs them.
- `farmer_app_views.sessionLog`, `app_user_stat`, `quiz_attempts` freshness not checked.
- MAU has no agreed company definition. This folder uses "any `app_launched` in the window".
