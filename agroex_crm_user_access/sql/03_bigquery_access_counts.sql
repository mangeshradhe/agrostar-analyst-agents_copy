-- BigQuery. Active AgroEx logins that are not delivery partners, counted by CRM access. Counts only, no names.
-- Checked 2026-12-23: no CRM row 309 (1 is a system account), CRM row but no email 46, both 341
-- (283 of the 341 also have one of the main AgroEx staff roles).
WITH ud AS (
  SELECT user_id, LOGICAL_OR(user_type = 'CRM') AS has_crm
  FROM `agrostar-data.prod_db_views.agro_user_userdata` GROUP BY 1
),
roles AS (  -- role ids read from username patterns, not confirmed: 11 ops manager, 12 accounts, 13 WH executive, 15 WH manager
  SELECT user_id, LOGICAL_OR(group_id IN (11, 12, 13, 15)) AS has_staff_role
  FROM `agrostar-data.prod_db_views.auth_user_groups` GROUP BY 1
)
SELECT CASE WHEN NOT IFNULL(ud.has_crm, FALSE) THEN 'No CRM row'
            WHEN TRIM(IFNULL(u.email, '')) = '' THEN 'CRM row but no email (OTP cannot be sent)'
            ELSE 'Both' END AS access,
       COUNT(DISTINCT u.id) AS logins,
       COUNT(DISTINCT IF(roles.has_staff_role, u.id, NULL)) AS logins_with_staff_role
FROM `agrostar-data.prod_db_views.auth_user` u
JOIN `agrostar-data.prod_db_views.delivery_userinformation` ui ON ui.username = u.username
LEFT JOIN ud ON ud.user_id = u.id
LEFT JOIN roles ON roles.user_id = u.id
WHERE CAST(u.is_active AS STRING) IN ('1', 'true')
  AND NOT EXISTS (SELECT 1 FROM `agrostar-data.prod_db_views.delivery_franchise` f WHERE f.user_info_id = u.username)
  AND NOT EXISTS (SELECT 1 FROM `agrostar-data.static_tables.delivery_deliveryboy` b WHERE b.user_info_id = u.username)
GROUP BY 1
ORDER BY logins DESC;
