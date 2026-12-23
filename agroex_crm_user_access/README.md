# AgroEx and CRM user access: file index

| File | What it is |
|---|---|
| `CLAUDE.md` | Short rule sheet: tables, rules, caveats |
| `sql/01_mysql_both_access.sql` | Staff set up for both CRM and AgroEx (MySQL, not run yet) |
| `sql/02_mysql_agroex_without_crm.sql` | AgroEx staff with no CRM access (MySQL, not run yet) |
| `sql/03_bigquery_access_counts.sql` | Counts by access type (BigQuery) |

## Does one username work for both?
It can. Both use the same `auth_user` row, but it depends on where the user was created first:

- **CRM first, then AgroEx with the same username:** both work. The CRM password stays.
- **AgroEx first:** only AgroEx works, because AgroEx user creation does not add the CRM row. Creating the same
  username through the CRM user API adds the CRM row only if a mobile number is sent.

## Role names
Operations manager `lmd_operations_manager`, warehouse manager `lmd_warehouse_manager`, warehouse executive
`lmd_warehouse_employee`, accounts `lmd_accounts_group`.

## Counts on 23 Dec 2026 (active, without delivery partners)
- No CRM access: 309, including 1 system account.
- CRM row but no email: 46.
- Both: 341, of which 283 have a main AgroEx staff role.

No staff names, emails or usernames are stored in this folder. Do not add any.
