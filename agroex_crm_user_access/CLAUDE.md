# AgroEx and CRM user access

Where AgroEx staff users live, and whether one username works for both AgroEx web and CRM.
Sources: MySQL `agrostar_crm` (login, roles) and `agrostar` (AgroEx profile), BigQuery `agrostar-data`.

## Query rules
- One login table for both: `auth_user`. Roles: `auth_user_groups` + `auth_group`.
- AgroEx profile: `delivery_userinformation`, joined on `username`.
- CRM access needs a `user_type = 'CRM'` row in `agro_user_userdata`, plus an email for the OTP.
- AgroEx access needs the profile, a role, and at least one facility and one state.
- Exclude delivery partners (`delivery_franchise`) and delivery boys, or they swamp the staff count.

## Caveats
- `auth_group` (role names) and the facility/state tables were not found in BigQuery. Use MySQL.
- BigQuery `auth_user` can be stale for deactivated users.
- AgroEx logins do not update `last_login`, so it only shows CRM use.
- No "dispatch executive" role was found in the code.

## File map
- `README.md`: how it works and dated counts.
- `sql/01_mysql_both_access.sql`, `sql/02_mysql_agroex_without_crm.sql`, `sql/03_bigquery_access_counts.sql`.

## Open commitments
- Run the two MySQL queries once and confirm role ids 11, 12, 13 and 15 in `auth_group`.
