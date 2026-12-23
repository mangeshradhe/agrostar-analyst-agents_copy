-- MySQL. AgroEx staff who are in auth_user but have no CRM access (no CRM row in agro_user_userdata).
-- NOT RUN YET: written from the code and table models. Needs agrostar and agrostar_crm on the same server.
SELECT u.id AS user_id, u.username, u.first_name, u.last_name, u.email,
       GROUP_CONCAT(DISTINCT g.name ORDER BY g.name SEPARATOR ', ') AS agroex_roles,
       u.date_joined
FROM agrostar_crm.auth_group g
JOIN agrostar_crm.auth_user_groups ug ON ug.group_id = g.id
JOIN agrostar_crm.auth_user u         ON u.id = ug.user_id
JOIN agrostar.delivery_userinformation ui ON ui.username = u.username
LEFT JOIN agrostar_crm.agro_user_userdata d ON d.user_id = u.id AND d.user_type = 'CRM'
WHERE g.name IN ('lmd_operations_manager', 'lmd_warehouse_manager',
                 'lmd_warehouse_employee', 'lmd_accounts_group')
  AND u.is_active = 1
  AND d.user_id IS NULL
GROUP BY u.id, u.username, u.first_name, u.last_name, u.email, u.date_joined
ORDER BY u.date_joined DESC;
