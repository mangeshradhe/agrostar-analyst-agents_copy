# Credit limit framework adoption

How many partner credit limit changes went through the system framework (Jira C30-8295).

| File | What it is |
|---|---|
| `sql/01_framework_credit_limit_changes.sql` | One row per framework approval (BigQuery) |

## Logic
- Table: `prod_db_views.wallet_creditwallettransaction`.
- Framework changes carry the fixed remark `Credit Limit changes applied as per the framework.`
- One approval writes one row per credit line, so count `reference_id` or partners, not rows.
- Manual changes are in the same table with `reason_id = 2` and other remarks, such as "Credit limit increased".

## Result on 23 Dec 2026, 10:21 AM IST
4 changes for 4 partners, all increases, Rs 3,70,000 in total.

## Caveats
- All 4 were made by the same user. Not confirmed if they are real approvals or post-release checks.
- Only applied changes are counted. Suggested, pending and part-approved requests are only in Mongo.
