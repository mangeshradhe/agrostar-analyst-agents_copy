-- MySQL. Staff whose one username is set up for both CRM and AgroEx web.
-- NOT RUN YET: written from the code and table models. Needs agrostar and agrostar_crm on the same server.
-- For one person, add: AND u.username = '...'
SELECT u.id AS user_id, u.username, u.first_name, u.last_name, u.email,
       GROUP_CONCAT(DISTINCT g.name ORDER BY g.name SEPARATOR ', ') AS agroex_roles,
       u.last_login AS last_crm_login
FROM agrostar_crm.auth_group g
JOIN agrostar_crm.auth_user_groups ug ON ug.group_id = g.id
JOIN agrostar_crm.auth_user u         ON u.id = ug.user_id
JOIN agrostar_crm.agro_user_userdata d ON d.user_id = u.id AND d.user_type = 'CRM'
JOIN agrostar.delivery_userinformation ui ON ui.username = u.username
WHERE g.name IN ('lmd_operations_manager', 'lmd_warehouse_manager',
                 'lmd_warehouse_employee', 'lmd_accounts_group')
  AND u.is_active = 1
  AND u.email <> ''
  AND EXISTS (SELECT 1 FROM agrostar.delivery_userinformation_facilities f
              WHERE f.userinformation_id = ui.username)
  AND EXISTS (SELECT 1 FROM agrostar.delivery_userinformation_states s
              WHERE s.userinformation_id = ui.username)
GROUP BY u.id, u.username, u.first_name, u.last_name, u.email, u.last_login
ORDER BY u.last_login DESC;
