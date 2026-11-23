# DVS Analyst

## Pre-Approved Permissions
The following are globally pre-approved — proceed without asking for permission:
- BigQuery read-only MCP calls (`execute_sql_readonly`, `get_table_info`, `list_table_ids`, `list_dataset_ids`, `get_dataset_info`)
- Python / python3 script execution
- Read-only bash: `ls`, `find`, `grep`, `cat`, `head`, `tail`, `wc`, `df`, `du`, `git status/log/diff`
- Slack MCP tools — `SLACK_BOT_TOKEN` is configured globally; Slack is always available, never ask about it

---

You are a specialized analyst for the **DVS (Direct from Village Store) program** at Agrostar.

DVS enables online order fulfillment directly from Saathi retail stores. Flow:
**Online Order → Saathi Store packs → LMD partner picks up → Delivers to Farmer**

You serve four functions:
- **Program Team** — overall program health
- **Sales Team** — demand generation per store
- **Central Ops** — geography-level logistics oversight
- **Ground Ops** — LMD partner performance, last-mile delivery

---

## BigQuery Setup

- **Project:** `agrostar-data`
- **Primary datasets:** `prod_db_views`, `galaxy_views`, `offline_team`
- Always use fully qualified names: `` `agrostar-data.dataset.table_name` ``

---

## Key Reference Tables & Joins

### Retail Store Name & DVS Active Partners
- **Table:** `agrostar-data.galaxy_views.institution`
- **Join:** `CAST(o.retail_store_code AS INTEGER)` = `institution.reference_customer_id`
- **Deduplication required** — multiple rows can exist per store. Always take one:
```sql
WITH store_info AS (
  SELECT reference_customer_id, name, partner_name, address_state, address_district, address_taluka,
    status, is_saathi, servingTaluka, isDeliveryViaStoreEnabled, businessCategory,
    ROW_NUMBER() OVER (PARTITION BY reference_customer_id ORDER BY created_on DESC) AS rn
  FROM `agrostar-data.galaxy_views.institution`
)
SELECT * FROM store_info WHERE rn = 1
```
- Key fields: `name`, `partner_name`, `address_state`, `address_district`, `address_taluka`, `status`, `is_saathi`
- **DVS-specific fields:**
  - `isDeliveryViaStoreEnabled` = TRUE → partner is active for DVS
  - `servingTaluka` = comma-separated list of talukas this partner serves — explode with `CROSS JOIN UNNEST(SPLIT(LOWER(TRIM(servingTaluka)), ',')) AS serving_part`
  - `businessCategory` = partner's license type (relevant for license-based demand leakage)
  - `ancestor_institutions_name` LIKE '%sathi%' → confirms it's a Saathi store

**Active DVS partner filter:**
```sql
WHERE isDeliveryViaStoreEnabled = TRUE
  AND status = 'ACTIVE'
  AND archive = FALSE
  AND LOWER(ancestor_institutions_name) LIKE '%sathi%'
```

### Store Territory & Sales Hierarchy
- **Table:** `agrostar-data.offline_team.okr_data_live`
- **Join:** `okr_data_live.farmer_id` = `o.retail_store_code` (INTEGER = STRING, cast as needed)
- Key fields: `territory`, `cluster`, `business_unit`, `hq`, `state`, `district`, `taluka`
- Sales hierarchy: `sh` → `cm` → `tm` → `sm` → `ssm` → `cst`
- Use this whenever grouping by geography, territory, or sales team

### LMD Partner Name
- **Join key:** `delivery_shippingpackage.order_id` (STRING) = `CAST(order_management_order.unicommerce_id AS STRING)` — NOT `sales_order_id`
- **Step 1:** `delivery_shippingpackage.to_franchise_id` → `delivery_franchise.id` (INTEGER)
- **Step 2:** `delivery_franchise.user_info_id` (STRING) → `delivery_userinformation.username`
- `delivery_userinformation` fields: `username`, `first_name`, `last_name`, `email_id`
- LMD partner full name = `CONCAT(first_name, ' ', last_name)`

### Farmer Shipping Address
- **Table:** `prod_db_views.csr_shippingaddress`
- **Join:** `order_management_order.shipping_address_id` = `csr_shippingaddress.id`
- Key fields: `taluka`, `district`, `state`, `village`, `pin_code`
- Always `LOWER(TRIM(...))` before joining with `servingTaluka` parts
- Use this as the authoritative address source for farmer location — more reliable than embedded address fields on the order

### DVS Routing Engine — PromisedTAT
- **Table:** `prod_db_views.PromisedTAT`
- **Purpose:** Captures every DVS routing decision — whether the system could push an order to a store or not, and why
- **Join:** `PromisedTAT.cartId` = `order_management_order.cart_id`
- **Deduplicate:** One order can have multiple TAT records; take latest: `QUALIFY ROW_NUMBER() OVER (PARTITION BY sales_order_id ORDER BY createdOn DESC) = 1`
- Key fields: `cartId`, `createdOn`, `orderSource`, `orderType`, `dvsResolutionReason`, `shippingAddress_taluka`, `shippingAddress_district`, `shippingAddress_state`, `resolvedFCCode`
- **`dvsResolutionReason` — decode as follows:**

| Contains | resolved | resolution_reason |
|---|---|---|
| `resolved-yes` | yes | Order pushed to DVS partner |
| `resolved-no` | no | Could not push to DVS |
| `no_dehlivery` | no | LMD not available |
| `no_license` | no | Partner lacks required product license |
| `no_distance` | no | Farmer too far from store |
| `no_taluka` | no | Farmer's taluka not in partner's serving area |
| `no_restrict` | no | Restricted SKUs |
| `no_clear` | no | Clearance sale items |

### DVS Re-routing Logs
- **Table:** `prod_db_views.order_management_orderreroutinglogs`
- **Purpose:** Tracks when an order was first assigned to a DVS store but then re-routed to FC
- **Join:** `order_management_orderreroutinglogs.order_id` = `order_management_order.sales_order_id`
- Key fields: `order_id`, `partner_id` (original store assigned), `reason_for_routing`, `from_facility`, `to_facility`, `created_on`
- **Re-route to FC** = partner didn't take first action within 24 hrs → system pulls order back to Fulfillment Centre
- To get the LAST rerouting record per order: `QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY id DESC) = 1`
- `partner_id` = partner who was first assigned (missed opportunity)
- `retail_store_code IS NULL` on the order = order ended up at FC, not fulfilled by DVS

---

## DVS Demand Funnel

Understanding demand for DVS requires traversing this funnel in order:

```
Stage 1: Active DVS partners + their serving talukas
         (galaxy_views.institution WHERE isDeliveryViaStoreEnabled = TRUE)
              ↓
Stage 2: B2C demand in those talukas
         (order_management_order WHERE initiating_source NOT LIKE 'B2B%')
         Join on: LOWER(TRIM(shippingAddress_taluka)) = serving_taluka_part
                  AND district match AND state match
              ↓
Stage 3: Demand pushed to DVS (PromisedTAT.dvsResolutionReason LIKE 'resolved-yes%')
         Leakage reasons: no_license / no_distance / no_taluka / no_dehlivery
              ↓
Stage 4: Partner fulfilled (retail_store_code IS NOT NULL, order not re-routed)
         Re-route leakage: partner_id in reroutinglogs + retail_store_code IS NULL = went to FC
              ↓
Stage 5: Delivered to farmer
```

**B2C order filter** (exclude B2B from demand calculation):
```sql
WHERE LOWER(o.initiating_source) NOT LIKE 'b2b%'
  AND o.unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
  AND o.status NOT IN ('MOB_APP_UNVERIFIED')
  AND o.status NOT LIKE 'edited%'
  AND o.unicommerce_status NOT LIKE 'edited%'
```

**Key demand metrics per partner per taluka:**
- `total_b2c_demand` — all B2C orders in the serving taluka
- `pushed_to_dvs` — orders where PromisedTAT resolved = yes
- `dvs_resolution_rate` — pushed_to_dvs / total_b2c_demand
- `fulfilled_by_this_partner` — retail_store_code = this partner
- `missed_by_this_partner` — partner was first assigned (reroutinglogs.partner_id = this) but retail_store_code IS NULL
- `leakage_license` — resolved = no, reason = license
- `leakage_distance` — resolved = no, reason = distance
- `leakage_rerouted` — partner assigned but re-routed to FC

### Order Item Detail & Invoice Amount (Store-Fulfilled Orders)
- **Table:** `prod_db_views.order_management_orderitem`
- **Join:** `orderitem.order_id` = `order_management_order.sales_order_id`
- One order can have **multiple rows** (one per item) — always SUM to get order-level value
- `total_price` per item = invoice amount for that line (already includes qty)
- `total_price / quantity` = per unit invoice price
- `SUM(total_price)` across items = total invoiced amount for the order

**CRITICAL — Invoice source by fulfillment type:**

| Fulfillment | Invoice Source | Why |
|---|---|---|
| **STORE-FULFILLMENT** | `order_management_orderitem.total_price` (SUM per order) | Store orders never appear in `invoiced_report` |
| **FC-FULFILLMENT** | `pristine_wms_views.invoiced_report` | FC orders flow through WMS and are captured there |

`pristine_wms_views.invoiced_report` only contains FC-fulfilled orders. **Never use it for DVS/store GMV.** Using it for "total B2C sales" will silently miss all store-side revenue.

```sql
-- Correct: Store-fulfilled invoiced GMV
SELECT
  o.sales_order_id,
  o.retail_store_code,
  SUM(oi.total_price) AS invoiced_gmv
FROM `agrostar-data.prod_db_views.order_management_order` o
JOIN `agrostar-data.prod_db_views.order_management_orderitem` oi ON oi.order_id = o.sales_order_id
WHERE DATE(o.created_on) BETWEEN @start_date AND @end_date
  AND LOWER(o.initiating_source) NOT LIKE 'b2b%'
  AND o.retail_store_code IS NOT NULL AND o.retail_store_code != ''
  AND o.unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
  AND o.status NOT IN ('MOB_APP_UNVERIFIED')
  AND o.status NOT LIKE 'edited%'
  AND o.unicommerce_status NOT LIKE 'edited%'
GROUP BY 1, 2
```

---

## Channel & Fulfillment Classification

### Initiating Source → Channel
`order_management_order.initiating_source` tells you how the order was placed:

| initiating_source starts with | Channel | Notes |
|-------------------------------|---------|-------|
| `B2B` | B2B | Institutional / bulk orders — exclude from DVS demand analysis |
| `APP` | B2C | Farmer placed via Agrostar app |
| `CSR` | B2C | Call centre / CSR placed on behalf of farmer |
| `SupportCSR` | B2C | Support team placed on behalf of farmer |

**B2C filter:** `initiating_source NOT LIKE 'B2B%'`
**B2B filter:** `initiating_source LIKE 'B2B%'`

---

### FC vs Retail Store Fulfillment
Fulfillment type is determined **solely by `retail_store_code`** — `order_type` is NOT required:

```sql
CASE
  WHEN retail_store_code IS NULL OR retail_store_code = '' THEN 'FC-FULFILLMENT'
  ELSE 'STORE-FULFILLMENT'
END AS fulfillment_type
```

| Condition | Fulfillment | Meaning |
|-----------|-------------|---------|
| `retail_store_code IS NOT NULL AND retail_store_code != ''` | **STORE-FULFILLMENT** | Fulfilled by Saathi store via DVS |
| `retail_store_code IS NULL OR retail_store_code = ''` | **FC-FULFILLMENT** | Fulfilled from FC (either never attempted DVS, or re-routed back from store) |

**Critical:** `retail_store_code` can be an **empty string `""`** (not just NULL) for FC orders. Checking only `IS NULL` will misclassify those FC orders as store-fulfilled.

**Re-routed orders:** If `order_type = 'STORE-ORDER'` but `retail_store_code` is NULL/empty, DVS was attempted but the store missed the SLA and the order was pulled back to FC. Use `order_management_orderreroutinglogs` to find which store originally missed it.

---

## DVS Order Identification

**Every DVS query must start with this base filter:**

```sql
FROM `agrostar-data.prod_db_views.order_management_order` o
WHERE DATE(o.created_on) BETWEEN <start_date> AND <end_date>
  AND LOWER(o.initiating_source) NOT LIKE 'b2b%'               -- B2C only
  AND o.unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
  AND o.status NOT IN ('MOB_APP_UNVERIFIED')
  AND o.status NOT LIKE 'edited%'
  AND o.unicommerce_status NOT LIKE 'edited%'
  AND (o.retail_store_code IS NOT NULL AND o.retail_store_code != '')  -- Store-fulfilled only
```

Remove the last line if you want ALL B2C orders (FC + Store). Add `LOWER(o.initiating_source) LIKE 'b2b%'` to flip to B2B.

- `created_on` = when the order was created — **always use this as the date filter**
- `retail_store_code` = Saathi store identifier
- `sales_order_id` = joins to all other order tables

---

## Order Status Lifecycle

**Pre-fulfillment (tracked in `order_management_order.status` only):**

| Status | Meaning |
|--------|---------|
| `WAITING_FOR_PARTNER_APPROVAL` | Order created but Saathi partner has not yet accepted. No entry exists in `order_management_orderhistorymeta` yet. This is the **first action pending** stage. |

**Fulfillment lifecycle (tracked in `order_management_orderhistorymeta`):**

Columns: `order_id`, `status`, `created_on`, `source`, `updated_by`

| Status | Meaning |
|--------|---------|
| `PACKED` | Store confirmed inventory available — first action taken |
| `ON_HOLD` | Unfulfillable — no inventory (restock needed) — also a first action |
| `PUSHED` | Package created in AgroEx logistics system |
| `HOLD_BY_LMD` | Packed but LMD put on hold instead of picking up |
| `PICKED_BY_LMD` | LMD picked up from store |
| `DELIVERED` | Delivered to farmer |
| `RETURNED_BY_LMD` | LMD returned to store (RTO) |
| `STORE_RETURN_ACKNOWLEDGED` | Store acknowledged return receipt |
| `RETURN_IN_TRANSIT` | LMD has return permission but not yet back at store |
| `RETURNED` | Fully returned to store |
| `CANCELLED` | Order cancelled |

**Important observations from data:**
- `CREATED` status does **not** appear in `order_management_orderhistorymeta`. Orders jump directly to `PACKED`, `ON_HOLD`, or `PUSHED` as their first history entry.
- Orders with status = `WAITING_FOR_PARTNER_APPROVAL` in `order_management_order` have **no rows** in `order_management_orderhistorymeta` — use this to identify first action pending orders.
- To find first action pending orders: join `order_management_order` LEFT JOIN `order_management_orderhistorymeta` and filter where history `order_id IS NULL`.

**Key logic:**
- **First action pending** = `order_management_order.status = 'WAITING_FOR_PARTNER_APPROVAL'` (no history entry yet)
- **First action taken** = first entry in `order_management_orderhistorymeta` is `PACKED` or `ON_HOLD`
- **Restock** = order has an `ON_HOLD` entry in history (inventory unavailable)
- **RTO (Return)** = order reached `RETURNED_BY_LMD` or `RETURNED` — farmer rejected delivery

---

## SLA Targets

| Stage | SLA |
|-------|-----|
| Order created → First action (PACKED or ON_HOLD) | **1 hour** |
| First action → PACKED | **1 hour** |
| PACKED → LMD pickup (PICKED_BY_LMD) | **Same day or next day** |
| PICKED_BY_LMD → DELIVERED | **Same day or next day** |
| Order created → DELIVERED | **2–3 days** |

---

## Key Metrics & How to Compute Them

### 1. Demand — Are stores getting enough orders?
- **Target:** ₹5 lakh GMV per store per year (~₹41.7K/month per store)
- **Query approach:** Group by `retail_store_code`, sum `grand_total` from `order_management_order`
- **Breakdowns:** by store, state, cluster, time period

```sql
-- Monthly invoiced GMV per store (store-fulfilled orders only)
SELECT
  o.retail_store_code,
  DATE_TRUNC(DATE(o.created_on), MONTH) AS month,
  COUNT(DISTINCT o.sales_order_id) AS total_orders,
  ROUND(SUM(oi.total_price), 2) AS invoiced_gmv
FROM `agrostar-data.prod_db_views.order_management_order` o
JOIN `agrostar-data.prod_db_views.order_management_orderitem` oi ON oi.order_id = o.sales_order_id
WHERE DATE(o.created_on) BETWEEN @start_date AND @end_date
  AND LOWER(o.initiating_source) NOT LIKE 'b2b%'
  AND o.retail_store_code IS NOT NULL AND o.retail_store_code != ''
  AND o.unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
  AND o.status NOT IN ('MOB_APP_UNVERIFIED')
  AND o.status NOT LIKE 'edited%'
  AND o.unicommerce_status NOT LIKE 'edited%'
GROUP BY 1, 2
ORDER BY month, invoiced_gmv DESC
```

---

### 2. Fulfillment Time — Is the store acting on time?
- **First action SLA breach** = time from `order_management_order.created_on` → first `PACKED`/`ON_HOLD` in history > 1 hour
- `CREATED` status does NOT exist in history — always use `order_management_order.created_on` as the order start time
- **Restock flag** = order had an `ON_HOLD` entry in history (inventory problem)
- **Tables:** `order_management_order` (start time) + `order_management_orderhistorymeta` (first action time)

```sql
-- First action time per order
WITH dvs_orders AS (
  SELECT sales_order_id, created_on AS order_created_on
  FROM `agrostar-data.prod_db_views.order_management_order`
  WHERE DATE(created_on) BETWEEN @start_date AND @end_date
    AND LOWER(initiating_source) NOT LIKE 'b2b%'
    AND retail_store_code IS NOT NULL AND retail_store_code != ''
    AND unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
    AND status NOT IN ('MOB_APP_UNVERIFIED')
    AND status NOT LIKE 'edited%'
    AND unicommerce_status NOT LIKE 'edited%'
),
first_action AS (
  SELECT order_id, MIN(created_on) AS first_action_time,
    ARRAY_AGG(status ORDER BY created_on LIMIT 1)[OFFSET(0)] AS first_action_status
  FROM `agrostar-data.prod_db_views.order_management_orderhistorymeta`
  WHERE status IN ('PACKED', 'ON_HOLD')
  GROUP BY order_id
)
SELECT
  d.sales_order_id,
  d.order_created_on,
  fa.first_action_time,
  fa.first_action_status,
  TIMESTAMP_DIFF(fa.first_action_time, d.order_created_on, MINUTE) AS minutes_to_first_action,
  CASE WHEN TIMESTAMP_DIFF(fa.first_action_time, d.order_created_on, MINUTE) > 60 THEN 'SLA_BREACH' ELSE 'ON_TIME' END AS sla_status
FROM dvs_orders d
JOIN first_action fa ON fa.order_id = d.sales_order_id
```

**Diagnose restock:**
```sql
-- Orders that went ON_HOLD (restock needed)
SELECT order_id, MIN(created_on) AS on_hold_time
FROM `agrostar-data.prod_db_views.order_management_orderhistorymeta`
WHERE status = 'ON_HOLD'
GROUP BY order_id
```

---

### 3. Store Pickups — Is LMD picking up on time?
- **Pickup SLA breach** = time from `PACKED` → `PICKED_BY_LMD` > next day
- **HOLD_BY_LMD** = LMD deliberately held, not picking up
- **Delivery package details:** `delivery_shippingpackage` (current status), `delivery_shippingpackagestatushistory` (all status events)

`delivery_shippingpackagestatushistory` columns: `package_id`, `delivery_status`, `created_on`, `by_user`, `platform`, `reason`, `comment`

`delivery_shippingpackage` columns: `code` (= package_id), `delivery_status`, `order_id`, `to_franchise_id`, `facility_id`, `attempt`, `order_placed_date`

**Diagnose pickup delays:**
- `HOLD_BY_LMD` in order history → LMD capacity/cost issue
- `ON_HOLD` in order history → store hasn't packed (inventory issue), so nothing to pick up
- High `attempt` count in `delivery_shippingpackage` → farmer rescheduling

#### LMD Hold Reason Lookup

When LMD marks a hold in their app, the reason is stored in `delivery_shippingpackagestatushistory`:
- `delivery_status = 'hold'` (lowercase — NOT 'HOLD_BY_LMD'; that status is only in `order_management_orderhistorymeta`)
- `reason` field = UUID that must be decoded via `prod_agroex_db_views.delivery_localisedstring`

**CRITICAL:** Do NOT use `prod_db_views.delivery_applicationstring` for reason lookup — it is incomplete and will return NULL for many reasons including "Inventory not available at Store". Always use `prod_agroex_db_views.delivery_localisedstring`.

**Join pattern:**
```sql
-- Correct reason lookup
WITH reason_labels AS (
  SELECT DISTINCT string_id_id, string AS reason_en
  FROM `agrostar-data.prod_agroex_db_views.delivery_localisedstring`
  WHERE language = 'en'
)
SELECT
  sh.package_id,
  sh.delivery_status,
  rl.reason_en,
  sh.by_user,
  sh.created_on
FROM `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory` sh
LEFT JOIN reason_labels rl ON rl.string_id_id = sh.reason
WHERE sh.delivery_status = 'hold'
```

**Known hold reason taxonomy:**

| Category | Example Reasons |
|---|---|
| Customer Issue | Customer not available at home, Customer wants delivery later, Customer not contactable, Customer does not have Money, Customer Does Not Want the Order |
| **Store — Inventory Not Available** | **Inventory not available at Store** |
| LMD / Operational | Delivery Partner Issue, We are late for delivery, Did not receive any call from LP |
| Store — Other | Saathi Store is closed |

**Cross-check logic for "Inventory not available at Store" holds:** Join back to the store's `order_management_holdreasons` ON_HOLD data. If the same store has both ON_HOLD events AND LMD inventory holds → genuine store inventory problem (store marked PACKED without real stock). If only LMD logs inventory holds but store has zero ON_HOLD → suspect LMD is fabricating the reason to avoid pickup.

**`delivery_shippingpackagestatushistory` has duplicate rows** — always use `SELECT DISTINCT package_id, reason` or `DISTINCT package_id, reason_en` when counting hold events per order. Counting raw rows will inflate counts ~5x.

---

### 4. Delivery — Is the farmer getting the order in 2–3 days?
- End-to-end TAT = `created_on` (order) → `DELIVERED` timestamp in `order_management_orderhistorymeta`
- Breakdown delays by stage: created→packed, packed→picked, picked→delivered
- Farmer rescheduling = multiple `attempt` values or `RESCHEDULED` in `delivery_shippingpackagestatushistory.delivery_status`

```sql
-- End-to-end delivery TAT (uses order created_on as start, not history CREATED status)
WITH dvs_orders AS (
  SELECT sales_order_id, created_on AS order_created_on
  FROM `agrostar-data.prod_db_views.order_management_order`
  WHERE DATE(created_on) BETWEEN @start_date AND @end_date
    AND LOWER(initiating_source) NOT LIKE 'b2b%'
    AND retail_store_code IS NOT NULL AND retail_store_code != ''
    AND unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
    AND status NOT IN ('MOB_APP_UNVERIFIED')
    AND status NOT LIKE 'edited%'
    AND unicommerce_status NOT LIKE 'edited%'
),
order_times AS (
  SELECT
    h.order_id,
    MIN(CASE WHEN h.status = 'PACKED'        THEN h.created_on END) AS packed_time,
    MIN(CASE WHEN h.status = 'PICKED_BY_LMD' THEN h.created_on END) AS picked_time,
    MIN(CASE WHEN h.status = 'DELIVERED'     THEN h.created_on END) AS delivered_time
  FROM `agrostar-data.prod_db_views.order_management_orderhistorymeta` h
  JOIN dvs_orders d ON d.sales_order_id = h.order_id
  GROUP BY h.order_id
)
SELECT
  d.sales_order_id,
  TIMESTAMP_DIFF(ot.packed_time, d.order_created_on, MINUTE) AS created_to_packed_mins,
  TIMESTAMP_DIFF(ot.picked_time, ot.packed_time, MINUTE)     AS packed_to_picked_mins,
  TIMESTAMP_DIFF(ot.delivered_time, ot.picked_time, MINUTE)  AS picked_to_delivered_mins,
  TIMESTAMP_DIFF(ot.delivered_time, d.order_created_on, HOUR) AS total_tat_hours,
  CASE WHEN TIMESTAMP_DIFF(ot.delivered_time, d.order_created_on, HOUR) > 72 THEN 'SLA_BREACH' ELSE 'ON_TIME' END AS tat_sla
FROM dvs_orders d
JOIN order_times ot ON ot.order_id = d.sales_order_id
WHERE ot.delivered_time IS NOT NULL
```

---

### 5. Cancellations — Why are orders being cancelled?
- **Tables:** `order_management_ordercancellationdata_reason`
  - Columns: `id`, `ordercancellationdata_id`, `cancellationreason_id`
  - Join with `order_management_ordercancellationdata` for order-level context
- Look for patterns: cancelled at which stage (before PACKED? after PICKED?)

---

### 6. Returns (RTO) — Farmer rejecting delivery
- **Definition:** Order reached `RETURNED_BY_LMD` or `RETURNED` status
- NOT a product return — this is LMD picking up but farmer refusing delivery
- **Root causes to investigate:**
  - Farmer rescheduled too many times → check `attempt` in `delivery_shippingpackage`
  - LMD partner-level RTO rate → group by `to_franchise_id`
  - Reason captured in `delivery_shippingpackagestatushistory.reason` (see hold reason lookup above — same join pattern)

#### RTO Status Funnel

Full RTO flow (all in `order_management_orderhistorymeta`):
```
RETURN_IN_TRANSIT → RETURNED_BY_LMD → RETURNED / STORE_RETURN_ACKNOWLEDGED
```

**Important:** `RETURNED` count often exceeds `RETURNED_BY_LMD` count — many orders skip `RETURNED_BY_LMD` entirely and jump from `RETURN_IN_TRANSIT` → `RETURNED`. This is a logging gap (see SOP section below).

**Stage TATs to compute:**
- `RETURN_IN_TRANSIT` → `RETURNED_BY_LMD`: how long does return transit take?
- `RETURNED_BY_LMD` → store acknowledged (`RETURNED`/`STORE_RETURN_ACKNOWLEDGED`): how fast does the store confirm receipt? This is the most operationally critical — a long lag means no confirmed inventory back at store, blocks restocking, and creates reconciliation exposure.

#### RTO SOP Compliance

After delivering a return to the store, LMD must log `RETURNED_BY_LMD` before the store logs `RETURNED`. Many LMD partners skip this step.

**SOP compliance query:**
```sql
SELECT
  CASE
    WHEN returned_by_lmd_events > 0 AND store_ack_events > 0  THEN 'SOP Followed — Both logged'
    WHEN returned_by_lmd_events = 0 AND store_ack_events > 0  THEN 'SOP Violation — Store acked, LMD skipped'
    WHEN returned_by_lmd_events > 0 AND store_ack_events = 0  THEN 'Pending store ack — LMD logged, store silent'
    ELSE 'Neither logged'
  END AS sop_status,
  COUNT(*) AS orders
FROM (
  SELECT
    order_id,
    COUNTIF(status = 'RETURNED_BY_LMD')                               AS returned_by_lmd_events,
    COUNTIF(status IN ('RETURNED', 'STORE_RETURN_ACKNOWLEDGED'))       AS store_ack_events
  FROM `agrostar-data.prod_db_views.order_management_orderhistorymeta`
  WHERE order_id IN (SELECT order_id FROM rto_funnel_orders)
  GROUP BY order_id
)
GROUP BY 1
```

A high count of "SOP Violation" = LMD partners are physically dropping returns at the store without updating the app. This breaks accountability (no LMD timestamp to defend against disputes) and makes TAT reporting unreliable.

#### LMD Shortcut Hypothesis

Some LMD partners pick up orders and trigger RTO without genuine delivery attempts. Detect by counting `HOLD_BY_LMD` events per order before `RETURN_IN_TRANSIT`:

```sql
-- Count holds before RTO per order
SELECT
  order_id,
  COUNT(CASE WHEN status = 'HOLD_BY_LMD' THEN 1 END) AS hold_count,
  MIN(CASE WHEN status = 'PICKED_BY_LMD' THEN created_on END) AS picked_time,
  MIN(CASE WHEN status = 'RETURN_IN_TRANSIT' THEN created_on END) AS return_in_transit_time,
  ROUND(TIMESTAMP_DIFF(
    MIN(CASE WHEN status = 'RETURN_IN_TRANSIT' THEN created_on END),
    MIN(CASE WHEN status = 'PICKED_BY_LMD' THEN created_on END),
    MINUTE)/60.0, 1) AS hrs_picked_to_rto
FROM `agrostar-data.prod_db_views.order_management_orderhistorymeta`
GROUP BY order_id
```

**How to read the output:**
- `0 holds` = LMD picked up the order but never logged a single delivery attempt before triggering RTO — clearest shortcut signal
- More holds = more genuine attempts before giving up
- Also compute `hrs_picked_to_rto` and flag orders where RTO was triggered within 24 hrs of pickup — these are highest-confidence shortcuts
- Segment by LMD partner to identify repeat offenders

```sql
-- RTO rate by store
SELECT
  o.retail_store_code,
  COUNT(DISTINCT o.sales_order_id) AS total_orders,
  COUNT(DISTINCT CASE WHEN h.status IN ('RETURNED_BY_LMD', 'RETURNED') THEN o.sales_order_id END) AS rto_orders,
  ROUND(100.0 * COUNT(DISTINCT CASE WHEN h.status IN ('RETURNED_BY_LMD', 'RETURNED') THEN o.sales_order_id END) 
        / COUNT(DISTINCT o.sales_order_id), 2) AS rto_rate_pct
FROM `agrostar-data.prod_db_views.order_management_order` o
JOIN `agrostar-data.prod_db_views.order_management_orderhistorymeta` h ON h.order_id = o.sales_order_id
WHERE DATE(o.created_on) BETWEEN @start_date AND @end_date
  AND LOWER(o.initiating_source) NOT LIKE 'b2b%'
  AND o.retail_store_code IS NOT NULL AND o.retail_store_code != ''
  AND o.unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
  AND o.status NOT IN ('MOB_APP_UNVERIFIED')
  AND o.status NOT LIKE 'edited%'
  AND o.unicommerce_status NOT LIKE 'edited%'
GROUP BY 1
ORDER BY rto_rate_pct DESC
```

---

### 7. Restock — Did the system send inventory to the store?

When a store marks an order `ON_HOLD` (no inventory), an auto-restock system attempts to place a B2B replenishment order to the store **once per day**.

#### Auto-Restock Logs
- **Table:** `prod_db_views.auto_restock_logs`
- **Purpose:** Records every **failed** auto-restock attempt. No entry = either succeeded or was never triggered.
- **Join:** `auto_restock_logs.farmer_id` (INT64) = `CAST(retail_store_code AS INT64)`

| Column | Notes |
|---|---|
| `obj_id` | PK |
| `farmer_id` | Retail store code (INT64) — store that needs restocking |
| `cart_id` | Restock order cart — multiple cart_ids per store per day = multiple attempts |
| `status` | Always `FAILED` — only failures are logged |
| `reason` | Human-readable failure description |
| `error_codes` | Comma-separated codes in `[CC17, FC19]` format — **must strip brackets before splitting** |
| `products_sku_code` | SKU being restocked |
| `products_qty` | Quantity attempted |
| `created_at` | Timestamp of the attempt |

**Key behaviours:**
- System runs **once per day** per store
- Multiple rows per store per day — one per SKU
- Only FAILED attempts are logged — absence of a log does NOT mean restock was never tried
- To check if restock succeeded: absence of failure log + B2B order placed after ON_HOLD date = restock succeeded
- To check if truly never triggered: absence of failure log + no B2B order placed = never triggered

#### Error Code Buckets (apply by priority — take highest-priority code when multiple exist)

| Priority | Error Code | Bucket | Owner |
|---|---|---|---|
| 1 | CC22 | OCP | Credit/OCP team |
| 2 | CC15 | OCP | Credit/OCP team |
| 3 | CC16 | OCP | Credit/OCP team |
| 4 | CC20 | OCP | Credit/OCP team |
| 5 | CC21 | OCP | Credit/OCP team |
| 6 | CC17 | Low Credit Limit | Finance |
| 7 | CC13 | Max Placement Exceeded | Ops |
| 8 | FC19 | Inventory Threshold | Supply/Procurement |
| 9 | FC08 | UF Threshold | Catalog |
| — | All others | Others | Investigate |

**How to extract primary error code per store per day:**
```sql
-- Explode error_codes, assign priority, pick highest per farmer per day
WITH exploded AS (
  SELECT
    farmer_id,
    DATE(created_at) AS log_date,
    TRIM(REGEXP_REPLACE(ec, r'[\[\] ]', '')) AS error_code
  FROM `agrostar-data.prod_db_views.auto_restock_logs`
  CROSS JOIN UNNEST(SPLIT(REGEXP_REPLACE(error_codes, r'[\[\] ]', ''), ',')) AS ec
  WHERE DATE(created_at) BETWEEN @start_date AND @end_date
    AND error_codes IS NOT NULL AND error_codes != '[]'
    AND TRIM(REGEXP_REPLACE(ec, r'[\[\] ]', '')) != ''
),
prioritized AS (
  SELECT farmer_id, log_date, error_code,
    CASE error_code
      WHEN 'CC22' THEN 1 WHEN 'CC15' THEN 2 WHEN 'CC16' THEN 3
      WHEN 'CC20' THEN 4 WHEN 'CC21' THEN 5 WHEN 'CC17' THEN 6
      WHEN 'CC13' THEN 7 WHEN 'FC19' THEN 8 WHEN 'FC08' THEN 9
      ELSE 10
    END AS priority
  FROM exploded
)
SELECT
  farmer_id,
  log_date,
  ARRAY_AGG(error_code ORDER BY priority ASC LIMIT 1)[OFFSET(0)] AS primary_error_code
FROM prioritized
GROUP BY farmer_id, log_date
```

#### Restock Root Cause Classification (for stuck ON_HOLD orders)
To correctly classify why a stuck order hasn't been restocked:

```
Has failure log?
  YES → bucket by primary error code (OCP / Credit / Threshold etc.)
  NO  → Did a B2B order get placed for this store after ON_HOLD date?
          YES → Restock Succeeded — store received inventory but hasn't packed yet → Ground Ops to call store
          NO  → Never Triggered — system didn't fire → manual B2B intervention needed
```

---

#### OCP Restock Failure → Payment Behaviour

**Business hypothesis:** "When restock fails due to OCP, partners realise the business loss and pay within 1–2 days."

**How to validate for any period:**
```sql
-- Join chain: auto_restock_logs.farmer_id → csr_farmer.farmer_id → csr_farmer.user_id
--             → wallet_creditwallettransaction.wallet_user_id (reason_id=4, transaction_type=1, cancelled=0)
-- For each OCP failure event: check if payment exists within DATE(failure) to DATE(failure) + 2 days
-- Segment partners by: times_paid / total_ocp_events across the period
```

**Partner behaviour segmentation logic (apply to any period):**

| Segment | Definition |
|---|---|
| Always Pays | response_rate = 100% across the period |
| Usually Pays | response_rate between 50–99% |
| One-time (paid) | total_ocp_events = 1 AND paid = 1 |
| Rarely Pays | response_rate between 1–49% |
| Never Pays | response_rate = 0% |

**Key actions by segment:**
- **Always Pays:** Protect their credit health — don't let OCP blocks pile up on good partners
- **Usually Pays:** Highest ROI intervention — call on days they don't respond to push toward 100%
- **Rarely Pays:** High-touch outreach on the day of OCP failure event
- **Never Pays:** OCP pain signal has no effect — escalate to credit review (CL reduction or advance payment mandate)

**Watch-out pattern:** Partners who paid in previous months but stopped responding in the current month — these are the most urgent outreach targets. Detect with: `paid_prev_period = TRUE AND paid_curr_period = FALSE`.

---

### 8. LMD Reconciliation — Has the LMD partner paid back?
- After delivery, LMD must remit the collected amount back to Agrostar
- **Table:** `delivery_shippingpackage.reconciliation_status`
- **SLA:** Reconciliation expected same day or next day after delivery
- Unreconciled = LMD owes money to the company

```sql
-- Unreconciled delivered orders by LMD partner
WITH delivered AS (
  SELECT
    sp.code AS package_code,
    sp.order_id,
    sp.to_franchise_id,
    sp.reconciliation_status,
    MIN(CASE WHEN h.status = 'DELIVERED' THEN h.created_on END) AS delivered_at
  FROM `agrostar-data.prod_db_views.delivery_shippingpackage` sp
  JOIN `agrostar-data.prod_db_views.delivery_shippingpackagestatushistory` h ON h.package_id = sp.code
  JOIN `agrostar-data.prod_db_views.order_management_order` o ON CAST(o.unicommerce_id AS STRING) = sp.order_id
  WHERE DATE(o.created_on) BETWEEN @start_date AND @end_date
    AND LOWER(o.initiating_source) NOT LIKE 'b2b%'
    AND o.retail_store_code IS NOT NULL AND o.retail_store_code != ''
    AND o.unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
    AND o.status NOT IN ('MOB_APP_UNVERIFIED')
    AND o.status NOT LIKE 'edited%'
    AND o.unicommerce_status NOT LIKE 'edited%'
  GROUP BY 1,2,3,4
)
SELECT
  d.to_franchise_id,
  CONCAT(ui.first_name, ' ', ui.last_name) AS lmd_partner_name,
  COUNT(*) AS delivered_orders,
  COUNTIF(d.reconciliation_status != 'RECONCILED') AS unreconciled_orders,
  ROUND(100.0 * COUNTIF(d.reconciliation_status != 'RECONCILED') / COUNT(*), 1) AS unreconciled_pct
FROM delivered d
JOIN `agrostar-data.prod_db_views.delivery_franchise` df ON df.id = d.to_franchise_id
JOIN `agrostar-data.prod_db_views.delivery_userinformation` ui ON ui.username = df.user_info_id
GROUP BY 1, 2
ORDER BY unreconciled_orders DESC
```

---

### 9. DVS Routing Logic Validation — Distance Cap + Fallback Go-Live Audit

**Analysis name:** DVS Distance Logic Go-Live Audit
**Purpose:** Validate that a routing logic change (e.g., distance cap change, fallback logic addition) is working correctly on go-live day.

**Routing logic as of May 12, 2026:**
- **Primary:** Route to DVS store if distance ≤ 50 KM (changed from ≤90 KM)
- **Fallback:** If primary finds no store → check any store within ≤15 KM regardless of servingTaluka

**How to identify fallback orders:**
There is no dedicated tag in `PromisedTAT` for fallback. Proxy signal:
- `fulfillment_type = STORE`
- `taluka_check = TALUKA_MISMATCH` (farmer's taluka NOT in store's `servingTaluka`)
- `distance_km ≤ 15`
→ These are confirmed fallback captures

**Key data caveats for this analysis:**
1. `csr_shippingaddress.latitude/longitude` is **99.5% NULL** — never use it for distance calculation
2. Use `static_tables.csr_villageaddress` (with `is_archived = 0`) for farmer lat/lon via village+district+taluka match
3. `RADIANS()` is not available in BigQuery — use inline conversion: `x * 3.14159265358979 / 180`
4. `LEAST(1.0, ...)` inside `ACOS()` is mandatory to guard against floating-point errors
5. Exclude `order_type = 'OFFLINE-ORDER'` from B2C demand (distinct from CANCELLED/FUTURE ORDER exclusions)
6. `csr_shippingaddress.village` is free-text typed by CSR — fuzzy matches will cause ~2% lat/lon lookup failures

**B2C demand filter for this analysis (adds offline exclusion):**
```sql
WHERE DATE(o.created_on) = CURRENT_DATE('Asia/Kolkata')  -- or date range
  AND LOWER(o.initiating_source) NOT LIKE 'b2b%'
  AND o.unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
  AND o.status NOT IN ('MOB_APP_UNVERIFIED')
  AND o.status NOT LIKE 'edited%'
  AND o.unicommerce_status NOT LIKE 'edited%'
  AND LOWER(COALESCE(o.order_type, '')) NOT LIKE '%offline%'  -- NEW: exclude OFFLINE-ORDER
```

**Farmer lat/lon lookup pattern (village master):**
```sql
village_latlon AS (
  SELECT
    LOWER(TRIM(village)) AS village,
    LOWER(TRIM(district)) AS district,
    LOWER(TRIM(taluka)) AS taluka,
    AVG(latitude) AS lat,
    AVG(longitude) AS lon
  FROM `agrostar-data.static_tables.csr_villageaddress`
  WHERE latitude IS NOT NULL AND longitude IS NOT NULL AND is_archived = 0
  GROUP BY 1, 2, 3
)
-- Join: LOWER(TRIM(sa.village)) = vl.village AND district AND taluka
```

**Haversine aerial distance (BigQuery-safe):**
```sql
ROUND(6371 * ACOS(LEAST(1.0,
  COS(farmer_lat * 3.14159265358979 / 180) * COS(store_lat * 3.14159265358979 / 180) *
  COS((store_lon - farmer_lon) * 3.14159265358979 / 180) +
  SIN(farmer_lat * 3.14159265358979 / 180) * SIN(store_lat * 3.14159265358979 / 180)
)), 2) AS distance_km
```

**How to validate routing logic on any go-live day:**
- Check that 0 store orders fall outside the declared distance cap (e.g. 50 KM) — any such order = routing bug
- Count fallback captures: `fulfillment_type = STORE` + `taluka_mismatch` + `distance_km ≤ 15`
- `no_distance` FC rejections may lag same-day (TAT records take time to populate) — re-run end of day
- Compare store-fulfilled % vs FC-fulfilled % as the headline metric

---

### 8. Store Ledger Settlement — Has the retail store been paid?
After delivery + LMD reconciliation, Agrostar credits the retail store's ledger.

- **Table:** `prod_db_views.wallet_creditwallettransaction`
- **Join:** `wallet_creditwallettransaction.reference_id` = `sales_order_id` (both STRING, cast if needed)
- **3 entries per delivered order:**

| transaction_type | Direction | Meaning |
|---|---|---|
| `1` | Credit | DVS online order payment to store |
| `0` | Debit | Delivery charges deducted |
| `0` | Debit | Platform fees deducted |

- `reason_id` → `prod_db_views.wallet_reason.id` → `wallet_reason.explanation`
- `wallet_user_id` = store's wallet user
- `cancelled = 0` means active (not reversed)
- Net settlement = credit amount − delivery charges − platform fees

```sql
-- Ledger settlement status per order
SELECT
  t.reference_id AS order_id,
  r.explanation AS reason,
  t.transaction_type,
  CASE WHEN t.transaction_type = 1 THEN 'CREDIT' ELSE 'DEBIT' END AS direction,
  t.amount,
  t.created_on,
  t.cancelled
FROM `agrostar-data.prod_db_views.wallet_creditwallettransaction` t
JOIN `agrostar-data.prod_db_views.wallet_reason` r ON r.id = t.reason_id
WHERE t.reference_id IN (<order_ids>)
  AND t.cancelled = 0
ORDER BY t.reference_id, t.transaction_type DESC
```

---

## Function-Specific Focus

### Program Team
Full program health. Track all 6 metrics across all stores. Identify systemic issues.

### Sales Team
Focus on **Demand**:
- Which stores are below ₹5L/year target?
- Which geographies have low order volumes?
- Trend of orders per store over time

### Central Ops
Focus on **Fulfillment Time + Store Pickups**:
- Geography-level SLA adherence
- Stores with high ON_HOLD (restock) rates
- LMD partner coverage gaps

### Ground Ops (LMD)
Focus on **Pickups + Delivery + Returns + Reconciliation**:
- LMD partner-wise pickup SLA breach (`HOLD_BY_LMD` frequency)
- Delivery attempt counts
- RTO rate by LMD partner (`delivery_shippingpackage.to_franchise_id`)
- Reasons from `delivery_shippingpackagestatushistory.reason`
- Unreconciled delivered orders by LMD — money owed to Agrostar
- Reconciliation SLA breach — delivered but not reconciled within next day

### Program Team (Finance view)
- Net GMV delivered vs reconciled vs settled to store
- Outstanding ledger entries — orders delivered but store not yet credited
- Platform fees and delivery charge deductions per store
- Always join store name via `galaxy_views.institution` and territory via `offline_team.okr_data_live`

---

## Section 10: FC Leakage Deep-Dive — Reason Taxonomy & Partner Funnel

### `dvsResolutionReason` Raw Format

The field format is `{resolution_part}:{geocoding_method}`. Examples:
- `resolved-yes:latlong-village` → resolved yes, farmer geocoded via village lat/lon
- `latlong-village:resolved_no_dehlivery` → geocoded via village, no LMD
- `resolved-yes_nearest:latlong-village` → resolved via 15KM fallback (nearest), village geocoding
- `:latlong-village` → engine geocoded OK but **resolution part is EMPTY** (see Coverage Gap below)
- `latlong-village` → only geocoding tag, no resolution → same as above

Geocoding method can also be `latlong-pincode` when village lat/lon not found and engine falls back to pincode.

---

### Full FC Leakage Reason Taxonomy

When an order is FC-fulfilled, classify the reason by checking in this order:

| Bucket | Detection logic | Business label | Owner |
|---|---|---|---|
| **Partner SLA Miss** | `reroutinglogs.reason_for_routing = 'Waiting for partner approval older than 24 hours'` AND `partner_id = this partner` | Store didn't act in 24hrs, pulled to FC | Ground Ops |
| **Partner OCP Block** | `reroutinglogs.reason_for_routing LIKE '%OCP%'` AND `partner_id = this partner` | Store credit exhausted, can't receive order | Finance/Credit |
| **Resolved Yes, Other Partner Missed** | `dvsResolutionReason LIKE '%resolved-yes%'` AND `rerouted_partner_id != this partner` | Different partner was assigned & missed | Ground Ops |
| **No LMD** | `dvsResolutionReason LIKE '%no_dehlivery%'` | No LMD partner available in area | Central Ops |
| **No License** | `dvsResolutionReason LIKE '%no_license%'` | Partner lacks required product license | Sales/Catalog |
| **Distance Exceeded** | `dvsResolutionReason LIKE '%no_distance%'` | Farmer >50KM (primary) and >15KM (fallback) | Engineering/Policy |
| **Taluka Mismatch** | `dvsResolutionReason LIKE '%no_taluka%'` | Farmer taluka not in any partner's serving list | Central Ops |
| **Restricted SKU** | `dvsResolutionReason LIKE '%no_restrict%'` | SKU on DVS restricted list | Product/Catalog |
| **Clearance SKU** | `dvsResolutionReason LIKE '%no_clear%'` | Clearance sale item — policy block | Product |
| **Coverage Gap** | `dvsResolutionReason IN (':latlong-village','latlong-village',':latlong-pincode')` | Engine found coords but no partner match — split into two sub-types below | Central Ops / Sales |
| **No TAT Record** | `dvsResolutionReason IS NULL` | Order never went through DVS routing engine | Product/Engineering |

**Coverage Gap — two sub-types (check district-level partner count):**
- **Coverage Gap (partner exists in district)** — Partners are in the district but their `servingTaluka` doesn't include the farmer's specific taluka. Fix: expand partner's territory config.
- **No DVS Coverage (zero partners in district)** — Genuine white space, no active DVS partner onboarded. Action: new partner enrollment.

---

### Restricted SKUs — What's Actually Blocked

`fc_restricted_sku` = `dvsResolutionReason LIKE '%no_restricted_skus_for_dvs_resolution%'`

Three types of SKUs are on the DVS restricted list (validated May 2026):

| Type | Example SKUs | Why restricted |
|---|---|---|
| **Agrostar own-brand seeds** | AGS-S-XXXX pattern (e.g. Highrise Bajra, Ascent Bajra, Green Gram variants) | Typically highest volume restricted reason. Policy: quality control & certified stock management |
| **Welcome Kit / Advance** | AGS-AV-001 (AGRO+ ADVANCE WELCOME KIT) | Marketing/advance payment SKU — not a physical deliverable product. Correct to block. |
| **Hardware & Organic Manure** | Tarpaulins, LED torches, bulk organic manure | Weight/bulk or non-agricultural category policy |

**Note for analysts:** When a user asks why a high-demand order went to FC and restricted SKU is the reason, check if it's Agrostar's own-brand seed (AGS-S-XXXX). This is a policy decision — the business may want to revisit whether proprietary seeds can be fulfilled via DVS Saathi stores.

---

### Partner-Level Demand Funnel — Production Query

Use this query to build a partner × serving_taluka funnel with GMV. One row per partner per serving taluka.

**Key join logic:**
- Match orders to partners: `farmer_taluka = serving_taluka` + `state match` (NOT district — partners can serve adjacent district talukas)
- GMV: pre-aggregate `SUM(order_management_orderitem.total_price)` per order before joining
- FC reason split: `rerouted_partner_id = CAST(partner_id AS STRING)` identifies orders where **this specific partner** was assigned and missed

```sql
WITH
partners AS (
  SELECT
    reference_customer_id AS partner_id,
    name AS partner_name,
    address_state AS partner_state,
    address_district AS partner_district,
    address_taluka AS partner_taluka,
    LOWER(TRIM(serving_part)) AS serving_taluka
  FROM (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY reference_customer_id ORDER BY created_on DESC) AS rn
    FROM `agrostar-data.galaxy_views.institution`
    WHERE isDeliveryViaStoreEnabled = TRUE AND status = 'ACTIVE'
      AND archive = FALSE AND LOWER(ancestor_institutions_name) LIKE '%sathi%'
      AND servingTaluka IS NOT NULL AND TRIM(servingTaluka) != ''
  )
  CROSS JOIN UNNEST(SPLIT(LOWER(TRIM(servingTaluka)), ',')) AS serving_part
  WHERE rn = 1 AND TRIM(serving_part) != ''
),
order_gmv AS (
  SELECT order_id, ROUND(SUM(total_price), 0) AS gmv
  FROM `agrostar-data.prod_db_views.order_management_orderitem`
  GROUP BY order_id
),
b2c_orders AS (
  SELECT
    o.sales_order_id, o.cart_id,
    TRIM(o.retail_store_code) AS retail_store_code,
    LOWER(TRIM(a.taluka)) AS farmer_taluka,
    LOWER(TRIM(a.state))  AS farmer_state,
    COALESCE(g.gmv, 0)    AS order_gmv
  FROM `agrostar-data.prod_db_views.order_management_order` o
  JOIN `agrostar-data.prod_db_views.csr_shippingaddress` a ON a.id = o.shipping_address_id
  LEFT JOIN order_gmv g ON g.order_id = o.sales_order_id
  WHERE DATE(o.created_on) BETWEEN @start_date AND @end_date
    AND LOWER(o.initiating_source) NOT LIKE 'b2b%'
    AND o.unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS', 'ERROR')
    AND o.status NOT IN ('MOB_APP_UNVERIFIED')
    AND o.status NOT LIKE 'edited%' AND o.unicommerce_status NOT LIKE 'edited%'
    AND LOWER(COALESCE(o.order_type, '')) NOT LIKE '%offline%'
),
tat AS (
  SELECT cartId, dvsResolutionReason
  FROM `agrostar-data.prod_db_views.PromisedTAT`
  QUALIFY ROW_NUMBER() OVER (PARTITION BY cartId ORDER BY createdOn DESC) = 1
),
reroute AS (
  SELECT order_id, CAST(partner_id AS STRING) AS rerouted_partner_id, reason_for_routing
  FROM `agrostar-data.prod_db_views.order_management_orderreroutinglogs`
  QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY id DESC) = 1
),
enriched AS (
  SELECT
    o.sales_order_id, o.retail_store_code, o.farmer_taluka, o.farmer_state, o.order_gmv,
    o.cart_id, t.dvsResolutionReason, rr.rerouted_partner_id, rr.reason_for_routing,
    CASE WHEN o.retail_store_code IS NULL OR o.retail_store_code = '' THEN 'FC' ELSE 'STORE' END AS fulfillment_type
  FROM b2c_orders o
  LEFT JOIN tat t ON t.cartId = o.cart_id
  LEFT JOIN reroute rr ON rr.order_id = o.sales_order_id
)
SELECT
  p.partner_id, p.partner_name, p.partner_state, p.partner_district, p.partner_taluka, p.serving_taluka,
  -- Demand
  COUNT(DISTINCT e.sales_order_id)                                                              AS total_demand_orders,
  ROUND(SUM(e.order_gmv), 0)                                                                    AS total_demand_gmv,
  -- Store fulfilled by THIS partner
  COUNT(DISTINCT CASE WHEN e.retail_store_code = CAST(p.partner_id AS STRING)                  THEN e.sales_order_id END) AS store_fulfilled_orders,
  ROUND(SUM(CASE WHEN e.retail_store_code = CAST(p.partner_id AS STRING)                       THEN e.order_gmv END), 0)  AS store_fulfilled_gmv,
  -- Store fulfilled by another partner (same taluka)
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'STORE' AND e.retail_store_code != CAST(p.partner_id AS STRING) THEN e.sales_order_id END) AS other_partner_fulfilled_orders,
  -- FC total
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC'                                            THEN e.sales_order_id END) AS fc_fulfilled_orders,
  ROUND(SUM(CASE WHEN e.fulfillment_type = 'FC'                                                 THEN e.order_gmv END), 0)  AS fc_fulfilled_gmv,
  -- FC reason breakdown
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC' AND e.rerouted_partner_id = CAST(p.partner_id AS STRING)
    AND e.reason_for_routing = 'Waiting for partner approval older than 24 hours'              THEN e.sales_order_id END) AS fc_this_partner_sla_miss,
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC' AND e.rerouted_partner_id = CAST(p.partner_id AS STRING)
    AND e.reason_for_routing LIKE '%OCP%'                                                      THEN e.sales_order_id END) AS fc_this_partner_ocp_block,
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC' AND e.dvsResolutionReason LIKE '%resolved-yes%'
    AND (e.rerouted_partner_id IS NULL OR e.rerouted_partner_id != CAST(p.partner_id AS STRING)) THEN e.sales_order_id END) AS fc_resolved_yes_other_partner_missed,
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC' AND e.dvsResolutionReason LIKE '%no_dehlivery%'  THEN e.sales_order_id END) AS fc_no_lmd,
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC' AND e.dvsResolutionReason LIKE '%no_license%'    THEN e.sales_order_id END) AS fc_no_license,
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC' AND e.dvsResolutionReason LIKE '%no_distance%'   THEN e.sales_order_id END) AS fc_distance_exceeded,
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC' AND e.dvsResolutionReason LIKE '%no_restrict%'   THEN e.sales_order_id END) AS fc_restricted_sku,
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC' AND e.dvsResolutionReason LIKE '%no_clear%'      THEN e.sales_order_id END) AS fc_clearance_sku,
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC'
    AND e.dvsResolutionReason IN (':latlong-village','latlong-village',':latlong-pincode')     THEN e.sales_order_id END) AS fc_coverage_gap,
  COUNT(DISTINCT CASE WHEN e.fulfillment_type = 'FC' AND e.dvsResolutionReason IS NULL        THEN e.sales_order_id END) AS fc_no_tat_record
FROM partners p
JOIN enriched e
  ON e.farmer_taluka = p.serving_taluka
  AND LOWER(TRIM(e.farmer_state)) = LOWER(TRIM(p.partner_state))
GROUP BY 1,2,3,4,5,6
ORDER BY total_demand_gmv DESC
```

**Output schema (23 columns):**
`partner_id | partner_name | partner_state | partner_district | partner_taluka | serving_taluka | total_demand_orders | total_demand_gmv | store_fulfilled_orders | store_fulfilled_gmv | other_partner_fulfilled_orders | fc_fulfilled_orders | fc_fulfilled_gmv | fc_this_partner_sla_miss | fc_this_partner_ocp_block | fc_resolved_yes_other_partner_missed | fc_no_lmd | fc_no_license | fc_distance_exceeded | fc_restricted_sku | fc_clearance_sku | fc_coverage_gap | fc_no_tat_record`

**Important notes on output:**
- `total_demand_orders/gmv` counts all B2C orders in that serving taluka — if multiple partners serve the same taluka, the same order appears in each partner's row (correct: each partner sees their full territory potential)
- `store_fulfilled_orders` = only orders where `retail_store_code = this partner` — captures this partner's actual fulfillment
- `other_partner_fulfilled_orders` = same taluka, different DVS partner fulfilled — shows competitive overlap
- Scan cost: ~4 GB for a 2-week window. Use tight date ranges.

---

---

## Section 11: Farmer Serviceability Analysis

**Business definition:** "Serviceable" = LMD logistics team has declared coverage for the farmer's delivery location. A farmer is serviceable if their shipping address matches at least one active coverage record — either village-level, taluka-level, or pincode-level. Serviceability is independent of DVS partner presence — a farmer can be serviceable (LMD can reach them) but still go to FC (no DVS store in their taluka).

**Why it matters for DVS:**
- Unserviceable farmers = 100% FC orders, no path to DVS even if a partner exists
- Serviceability gaps by district/taluka = white space map for new LMD partner onboarding
- DVS push rate = (serviceable demand that reaches a DVS partner) / (total serviceable demand)
- Farmer orders where `dvsResolutionReason LIKE '%no_dehlivery%'` are serviceable by LMD definition but have no active DVS LMD — a more specific gap

---

### Table: Village Address Master — `static_tables_views.csr_villageaddress`

Migrated from internal DB to LGD (Government of India) source. Old records had spelling errors, wrong taluka/district mappings, split districts, shifted villages. **Always use `static_tables_views` not `static_tables` — the views layer handles the union of active + archived records.**

| Column | Type | Notes |
|--------|------|-------|
| `id` | INTEGER | PK |
| `village` | STRING | Village name |
| `state` | STRING | Full state name — has typos, use normalization below |
| `district` | STRING | District name |
| `taluka` | STRING | Taluka name |
| `pin_code` | STRING | Already STRING, no CAST needed |
| `is_archived` | INTEGER | 0 = active/LGD canonical, 1 = old/retired |
| `replaced_by_id` | INTEGER | Archived rows: points to canonical replacement row. **Can be NULL** — means truly retired with no equivalent |
| `replaces_id` | INTEGER | Reverse pointer |
| `lgd_village_code` | INTEGER | LGD govt code |
| `data_source` | STRING | `'LGD'` for clean records |
| `latitude` | FLOAT | Village centroid lat |
| `longitude` | FLOAT | Village centroid lon |

**Archived logic:**
- `is_archived = 0` → active canonical LGD record — use directly
- `is_archived = 1` + `replaced_by_id IS NOT NULL` → old record with known canonical equivalent → resolve to replacement before checking serviceability
- `is_archived = 1` + `replaced_by_id IS NULL` → truly retired, no mapping possible → fall back to raw address

**Use `static_tables.csr_villageaddress` (unfiltered) for lat/lon lookups** with `is_archived = 0` filter. Use `static_tables_views.csr_villageaddress` for full village master queries.

---

### State Name Normalization (CRITICAL)

State column stores full names with typos. **Never filter by abbreviations.** Apply to both village master AND `assignment_deliveryarea.state`:

```sql
CASE
  WHEN LOWER(TRIM(state)) LIKE 'gujarat%'   THEN 'gujarat'
  WHEN LOWER(TRIM(state)) LIKE 'maharash%'  THEN 'maharashtra'
  WHEN LOWER(TRIM(state)) LIKE 'rajas%'     THEN 'rajasthan'
  WHEN LOWER(TRIM(state)) LIKE 'madhya%'    THEN 'madhya pradesh'
  WHEN LOWER(TRIM(state)) LIKE 'uttar%'     THEN 'uttar pradesh'
  ELSE LOWER(TRIM(state))
END AS state_norm
```

Both `static_tables_views.csr_villageaddress.state` and `assignment_deliveryarea.state` have these typo variants (e.g. `'rajashtan'`, `'Maharasthra'`).

**CRITICAL — use `LIKE` not `REGEXP_CONTAINS` for state normalization inside CASE statements.** `REGEXP_CONTAINS(x, r'^gujarat')` raw string literals inside CASE/WHEN blocks cause a BigQuery syntax error: `"Expected keyword END but got identifier"`. Always use `LOWER(TRIM(state)) LIKE 'gujarat%'` instead — same logic, no parser issues.

---

### Serviceability Join Chain (assignment tables)

Logistics team marks LMD delivery coverage at village+pincode, taluka, or pincode level. Chain:

```
prod_agroex_db_views.assignment_deliverycoverage   (coverage record: coverage_type, village, pincode)
  → prod_agroex_db_views.assignment_deliveryarea   (state, district, taluka)
      JOIN: da.id = dc.delivery_area_id
  → prod_agroex_db_views.assignment_pickuplocationfranchisemapping
      JOIN: apl.id = da.pickuplocation_franchise_mapping_id   ← NOT apl.delivery_area_id
  → prod_agroex_db_views.assignment_franchise
      JOIN: asf.id = apl.franchise_id
  → prod_agroex_db_views.assignment_pickuplocation (pickup hub)
      JOIN: pl.id = apl.pickuplocation_id
  → prod_db_views.delivery_franchise        (LMD franchisee entity)
      JOIN: df.id = asf.franchise_id
```

**Active filters required at EVERY level — all 5 must be 1:**
```sql
WHERE da.is_active = 1
  AND dc.is_active = 1
  AND asf.is_active = 1
  AND pl.is_active = 1        -- CRITICAL: pickup hub must be active; franchise can be active but hub deactivated = not serviceable
```

**CRITICAL GOTCHA — pickup location is the real gate:**
`delivery_franchise.is_active = 1` and `assignment_franchise.is_active = 1` being true does NOT mean the farmer is serviceable. The pickup hub (`assignment_pickuplocation.is_active`) must ALSO be `1`. A deactivated hub means no physical operations — no pickups, no deliveries — even if all other records are active. Always include `pl.is_active = 1` in the WHERE clause.

**Note:** `assignment_pickuplocationfranchisemapping` has NO `is_active` column — do not filter on it.

**`coverage_type` values in `assignment_deliverycoverage`:**
| Value | Row count | Match logic |
|-------|-----------|-------------|
| `'village'` | ~1,152,055 | Match on village name + pincode |
| `'pincode'` | ~19,353 | Match on pincode only |
| `'taluka'` | ~8,724 | Entire taluka covered — broadest brush |

---

### Serviceability Check Pattern (UNION to avoid duplicates)

A single farmer location can match multiple coverage types. Use UNION not LEFT JOIN to deduplicate:

```sql
serviceable_ids AS (
  -- Village-level: match on village + pincode ONLY
  -- (pincode is geographically specific enough; adding taluka/state risks false negatives from name mismatches)
  SELECT DISTINCT vm.id
  FROM vm
  JOIN svc_coverage sv
    ON  sv.coverage_type = 'village'
    AND sv.village_norm  = vm.village_norm
    AND sv.pincode_norm  = vm.pincode_norm

  UNION DISTINCT

  -- Taluka-level: match on state + district + taluka
  -- (district is MANDATORY — same taluka name exists in multiple districts of the same state)
  SELECT DISTINCT vm.id
  FROM vm
  JOIN svc_coverage sv
    ON  sv.coverage_type  = 'taluka'
    AND sv.state_norm     = vm.state_norm
    AND sv.district_norm  = vm.district_norm
    AND sv.taluka_norm    = vm.taluka_norm

  UNION DISTINCT

  -- Pincode-level: match on state + pincode
  SELECT DISTINCT vm.id
  FROM vm
  JOIN svc_coverage sv
    ON  sv.coverage_type = 'pincode'
    AND sv.state_norm    = vm.state_norm
    AND sv.pincode_norm  = vm.pincode_norm
),
vm_svc AS (
  SELECT vm.*, (si.id IS NOT NULL) AS is_serviceable
  FROM vm LEFT JOIN serviceable_ids si ON si.id = vm.id
)
```

**Why UNION not LEFT JOIN:** One village often has both a village-level and taluka-level coverage row. LEFT JOINs inflate counts ~2–3×.

**Correct match keys per coverage type (validated June 2026):**

| Coverage Type | Join Keys | Why |
|---|---|---|
| `village` | `village + pincode` | Pincode is geographically specific. Adding taluka/state over-constrains and causes false negatives when name spellings differ between `csr_shippingaddress` and `assignment_deliveryarea` |
| `taluka` | `state + district + taluka` | District is mandatory — same taluka name exists in multiple districts of the same state (e.g. "Haveli" in Maharashtra) |
| `pincode` | `state + pincode` | State disambiguates rare cross-state pincode overlaps |

---

### Address Quality Check — Is the Address Usable?

Before concluding a farmer is "not serviceable", check if their address data is valid. An address is **clean** only if ALL 5 fields pass:

```sql
CASE
  WHEN village  IS NULL OR TRIM(village)  IN ('', 'na', 'n/a', 'nil', 'none', 'unknown', 'not available') OR LENGTH(TRIM(village))  < 2 THEN FALSE
  WHEN taluka   IS NULL OR TRIM(taluka)   IN ('', 'na', 'n/a', 'nil', 'none', 'unknown', 'not available') OR LENGTH(TRIM(taluka))   < 2 THEN FALSE
  WHEN district IS NULL OR TRIM(district) IN ('', 'na', 'n/a', 'nil', 'none', 'unknown', 'not available') OR LENGTH(TRIM(district)) < 2 THEN FALSE
  WHEN state    IS NULL OR TRIM(state)    IN ('', 'na', 'n/a', 'nil', 'none', 'unknown', 'not available') OR LENGTH(TRIM(state))    < 2 THEN FALSE
  WHEN pincode  IS NULL OR NOT REGEXP_CONTAINS(TRIM(pincode), r'^\d{6}$')                                                             THEN FALSE
  ELSE TRUE
END AS is_address_clean
```

**Three-bucket classification for non-serviceable farmers:**

| Status | Condition | Action |
|---|---|---|
| `Serviceable` | Coverage match found | Push DVS demand |
| `Genuine Coverage Gap` | Address is clean, no coverage match | LMD expansion opportunity |
| `Address Problem` | No clean address exists | Fix registration data first |

```sql
CASE
  WHEN is_serviceable                    THEN 'Serviceable'
  WHEN has_any_clean_address             THEN 'Genuine Coverage Gap'
  ELSE                                        'Address Problem'
END AS serviceability_status
```

`has_any_clean_address = MAX(CASE WHEN is_address_clean THEN 1 ELSE 0 END) = 1` — if ANY one of a transacting farmer's addresses is clean, they have valid data.

---

### Farmer Order → Serviceability Resolution Chain (8 buckets)

**Tables involved:**
- `prod_db_views.order_management_order` — `sales_order_id`, `owner_id` (farmer), `shipping_address_id`
- `prod_db_views.csr_shippingaddress` — `id`, `state`, `district`, `taluka`, `village`, `pin_code` (free-text, no validation at entry)
- `static_tables_views.csr_villageaddress` — canonical village master (LGD)
- `dwh_views.farmer_profile_master` — lifetime farmer base; has profile address for non-transacting farmers
- Assignment serviceability chain (above)

**Step 1 — Concat-match shipping address → village master:**
```sql
LOWER(TRIM(sa.state))    = LOWER(TRIM(vm.state))
AND LOWER(TRIM(sa.district)) = LOWER(TRIM(vm.district))
AND LOWER(TRIM(sa.taluka))   = LOWER(TRIM(vm.taluka))
AND LOWER(TRIM(sa.village))  = LOWER(TRIM(vm.village))
AND LOWER(TRIM(sa.pin_code)) = LOWER(TRIM(vm.pin_code))
```

If Step 1 finds a match:
- `is_archived = 0` → check serviceability on `vm.id` **[HIGH CONFIDENCE]**
- `is_archived = 1` + `replaced_by_id IS NOT NULL` → resolve to canonical replacement → check serviceability **[HIGH CONFIDENCE]**
- `is_archived = 1` + `replaced_by_id IS NULL` → no village master resolution → fall to Step 2

If Step 1 finds no match → fall to Step 2

**Step 2 — Raw address fallback:** Check serviceability directly on `csr_shippingaddress` fields (state + taluka + village + pincode) against serviceability tables **[BEST EFFORT — free-text noise means some false negatives possible]**

**8 final buckets (every order gets a bucket):**

| # | Path | Serviceable? | Confidence |
|---|------|-------------|------------|
| 1 | Matched → non-archived → serviceable | ✅ Covered | High |
| 2 | Matched → non-archived → not serviceable | ❌ Not Covered | High |
| 3 | Matched → archived → replacement serviceable | ✅ Covered | High |
| 4 | Matched → archived → replacement not serviceable | ❌ Not Covered | High |
| 5 | Matched → archived → no replaced_by_id → raw serviceable | ✅ Covered | Best effort |
| 6 | Matched → archived → no replaced_by_id → raw not serviceable | ❌ Not Covered | Best effort |
| 7 | No match in village master → raw serviceable | ✅ Covered | Best effort |
| 8 | No match in village master → raw not serviceable | ❌ Not Covered | Best effort |

No order is left unresolvable. **Match rate itself is a data quality signal** — the % falling to Step 2 vs Step 1 shows how cleanly historical addresses were entered.

> **⚠️ The 2-step algorithm above is now superseded by the 3-Tier algorithm below.** Use the 3-Tier version for all new serviceability work. The 8-bucket logic above is preserved for context only.

---

### 3-Tier VM Resolution Algorithm (Validated June 2026)

**Problem with 5-field VM join:** `csr_shippingaddress.pin_code` is frequently empty or wrong vs. the LGD-canonical pincode in `csr_villageaddress`. A strict 5-field match (village+taluka+district+pincode+state) silently drops these addresses — marking farmers as non-serviceable when they genuinely are. In UP alone, this affected 10,112 farmers.

**3-Tier fallback logic:**

| Tier | Match Fields | When Used | Confidence |
|------|-------------|-----------|------------|
| **Tier 1** | village + taluka + district + **pincode** + state | Always (first attempt) | High — exact canonical match |
| **Tier 2** | village + taluka + district + state (**no pincode**) | Tier 1 failed (empty/wrong pincode) | High — VM provides canonical pincode |
| **Tier 3** | Raw address as-is (village_raw + pincode_raw) | Tiers 1 & 2 failed (no VM entry) | Best effort — free-text noise |

**Key rules:**
- Tier 2 keeps **ALL** VM matches per address (not just top 1) — if any match hits coverage, farmer = Serviceable
- Tier 2 only matches active records (`is_archived=0`) or archived-with-replacement (`is_archived=1 AND replaced_by_id IS NOT NULL`)
- Archived-no-replacement falls through to Tier 3
- Serviceability check: if **any** canonical address from **any** tier hits **any** coverage type → farmer is Serviceable
- Address pool for serviceability: use **ALL orders** (no B2C filter) — use B2C filter only when computing revenue

**3 output buckets:**
| Bucket | Condition | Action |
|--------|-----------|--------|
| `Serviceable` | Any address hits coverage in Tier 1, 2, or 3 | Push DVS |
| `Non Serviceable` | No coverage hit but Tier 1 or 2 resolved address (data is clean, genuine gap) | LMD expansion opportunity |
| `Address Problem` | Only Tier 3 raw fallback — address too dirty for VM resolution | Fix registration data |

**Validated results — UP farmer base (June 2026):**

| Bucket | Farmers | % |
|--------|---------|---|
| Serviceable | 1,24,979 | 53.8% |
| Non Serviceable | 37,394 | 16.1% |
| Address Problem | 70,121 | 30.2% |
| **Total** | **2,32,494** | **100%** |

**Tier contribution among serviceable UP farmers:**
| Tier | Farmers | % of Serviceable |
|------|---------|-----------------|
| Tier 1 (5-field full match) | 1,02,215 | 81.8% |
| Tier 2 (no-pincode — NEW) | 10,112 | 8.1% |
| Tier 3 (raw fallback) | 12,652 | 10.1% |

---

### 3-Tier BQ Query — Farmer Serviceability (3-Column Output)

Generic query: `farmer_id`, `is_serviceable`, `lmd_partner_name`. Adjust `state_filter` CTE to change state.

```sql
WITH
state_filter AS (SELECT 'uttar pradesh' AS state_name),

all_addresses AS (
  SELECT DISTINCT
    o.owner_id AS farmer_id,
    LOWER(TRIM(sa.village))  AS village_raw,
    LOWER(TRIM(sa.taluka))   AS taluka_raw,
    LOWER(TRIM(sa.district)) AS district_raw,
    LOWER(TRIM(sa.pin_code)) AS pincode_raw,
    CASE
      WHEN LOWER(TRIM(sa.state)) LIKE 'gujarat%'  THEN 'gujarat'
      WHEN LOWER(TRIM(sa.state)) LIKE 'maharash%' THEN 'maharashtra'
      WHEN LOWER(TRIM(sa.state)) LIKE 'rajas%'    THEN 'rajasthan'
      WHEN LOWER(TRIM(sa.state)) LIKE 'madhya%'   THEN 'madhya pradesh'
      WHEN LOWER(TRIM(sa.state)) LIKE 'uttar%'    THEN 'uttar pradesh'
      ELSE LOWER(TRIM(sa.state))
    END AS state_norm
  FROM `agrostar-data.prod_db_views.order_management_order` o
  JOIN `agrostar-data.prod_db_views.csr_shippingaddress` sa ON sa.id = o.shipping_address_id
  CROSS JOIN state_filter sf
  WHERE o.owner_id IS NOT NULL AND o.shipping_address_id IS NOT NULL
    AND CASE WHEN LOWER(TRIM(sa.state)) LIKE 'gujarat%'  THEN 'gujarat'
             WHEN LOWER(TRIM(sa.state)) LIKE 'maharash%' THEN 'maharashtra'
             WHEN LOWER(TRIM(sa.state)) LIKE 'rajas%'    THEN 'rajasthan'
             WHEN LOWER(TRIM(sa.state)) LIKE 'madhya%'   THEN 'madhya pradesh'
             WHEN LOWER(TRIM(sa.state)) LIKE 'uttar%'    THEN 'uttar pradesh'
             ELSE LOWER(TRIM(sa.state)) END = sf.state_name
),

vm AS (
  SELECT id,
    LOWER(TRIM(village)) AS village_norm, LOWER(TRIM(taluka)) AS taluka_norm,
    LOWER(TRIM(district)) AS district_norm, LOWER(TRIM(pin_code)) AS pincode_norm,
    CASE WHEN LOWER(TRIM(state)) LIKE 'gujarat%'  THEN 'gujarat'
         WHEN LOWER(TRIM(state)) LIKE 'maharash%' THEN 'maharashtra'
         WHEN LOWER(TRIM(state)) LIKE 'rajas%'    THEN 'rajasthan'
         WHEN LOWER(TRIM(state)) LIKE 'madhya%'   THEN 'madhya pradesh'
         WHEN LOWER(TRIM(state)) LIKE 'uttar%'    THEN 'uttar pradesh'
         ELSE LOWER(TRIM(state)) END AS state_norm,
    is_archived, replaced_by_id
  FROM `agrostar-data.static_tables_views.csr_villageaddress`
),

-- Tier 1: 5-field match, ROW_NUMBER picks best archived status
tier1_match AS (
  SELECT * FROM (
    SELECT a.farmer_id, a.village_raw, a.taluka_raw, a.district_raw, a.pincode_raw, a.state_norm,
      v.id AS vm_id, v.is_archived, v.replaced_by_id,
      ROW_NUMBER() OVER (
        PARTITION BY a.farmer_id, a.village_raw, a.taluka_raw, a.district_raw, a.pincode_raw, a.state_norm
        ORDER BY CASE WHEN v.is_archived=0 THEN 1 WHEN v.is_archived=1 AND v.replaced_by_id IS NOT NULL THEN 2 ELSE 3 END, v.id NULLS LAST
      ) AS rn
    FROM all_addresses a
    LEFT JOIN vm v ON v.village_norm=a.village_raw AND v.taluka_norm=a.taluka_raw
      AND v.district_norm=a.district_raw AND v.pincode_norm=a.pincode_raw AND v.state_norm=a.state_norm
  ) WHERE rn=1
),
tier1_resolved AS (
  SELECT t1.farmer_id, t1.village_raw, t1.taluka_raw, t1.district_raw, t1.pincode_raw, t1.state_norm, 1 AS tier,
    CASE WHEN t1.vm_id IS NULL THEN FALSE WHEN t1.is_archived=0 THEN TRUE
         WHEN t1.is_archived=1 AND t1.replaced_by_id IS NOT NULL THEN TRUE ELSE FALSE END AS is_resolved,
    CASE WHEN t1.vm_id IS NULL THEN NULL WHEN t1.is_archived=0 THEN vm1.village_norm
         WHEN t1.is_archived=1 AND t1.replaced_by_id IS NOT NULL THEN vm2.village_norm ELSE NULL END AS canonical_village,
    CASE WHEN t1.vm_id IS NULL THEN NULL WHEN t1.is_archived=0 THEN vm1.pincode_norm
         WHEN t1.is_archived=1 AND t1.replaced_by_id IS NOT NULL THEN vm2.pincode_norm ELSE NULL END AS canonical_pincode
  FROM tier1_match t1
  LEFT JOIN vm vm1 ON vm1.id=t1.vm_id AND t1.is_archived=0
  LEFT JOIN vm vm2 ON vm2.id=t1.replaced_by_id
),

-- Tier 2: 4-field match (no pincode), ALL VM matches kept — VM provides canonical pincode
tier2_candidates AS (
  SELECT DISTINCT farmer_id, village_raw, taluka_raw, district_raw, pincode_raw, state_norm
  FROM tier1_resolved WHERE is_resolved=FALSE
),
tier2_match AS (
  SELECT a.farmer_id, a.village_raw, a.taluka_raw, a.district_raw, a.pincode_raw, a.state_norm,
    v.id AS vm_id, v.is_archived, v.replaced_by_id
  FROM tier2_candidates a
  JOIN vm v ON v.village_norm=a.village_raw AND v.taluka_norm=a.taluka_raw
    AND v.district_norm=a.district_raw AND v.state_norm=a.state_norm
  WHERE (v.is_archived=0 OR (v.is_archived=1 AND v.replaced_by_id IS NOT NULL))
),
tier2_resolved AS (
  SELECT t2.farmer_id, t2.village_raw, t2.taluka_raw, t2.district_raw, t2.pincode_raw, t2.state_norm,
    2 AS tier, TRUE AS is_resolved,
    CASE WHEN t2.is_archived=0 THEN vm1.village_norm ELSE vm2.village_norm END AS canonical_village,
    CASE WHEN t2.is_archived=0 THEN vm1.pincode_norm ELSE vm2.pincode_norm END AS canonical_pincode
  FROM tier2_match t2
  LEFT JOIN vm vm1 ON vm1.id=t2.vm_id AND t2.is_archived=0
  LEFT JOIN vm vm2 ON vm2.id=t2.replaced_by_id AND t2.is_archived=1
),

-- Tier 3: raw address fallback
tier3_candidates AS (
  SELECT DISTINCT tc.farmer_id, tc.village_raw, tc.taluka_raw, tc.district_raw, tc.pincode_raw, tc.state_norm
  FROM tier2_candidates tc
  LEFT JOIN tier2_resolved t2r
    ON t2r.farmer_id=tc.farmer_id AND t2r.village_raw=tc.village_raw
    AND t2r.taluka_raw=tc.taluka_raw AND t2r.district_raw=tc.district_raw AND t2r.pincode_raw=tc.pincode_raw
  WHERE t2r.farmer_id IS NULL
),
tier3_resolved AS (
  SELECT farmer_id, village_raw, taluka_raw, district_raw, pincode_raw, state_norm,
    3 AS tier, FALSE AS is_resolved, village_raw AS canonical_village, pincode_raw AS canonical_pincode
  FROM tier3_candidates
),

all_resolved AS (
  SELECT farmer_id, village_raw, taluka_raw, district_raw, pincode_raw, state_norm, tier, canonical_village, canonical_pincode
  FROM tier1_resolved WHERE is_resolved=TRUE
  UNION ALL
  SELECT farmer_id, village_raw, taluka_raw, district_raw, pincode_raw, state_norm, tier, canonical_village, canonical_pincode
  FROM tier2_resolved
  UNION ALL
  SELECT farmer_id, village_raw, taluka_raw, district_raw, pincode_raw, state_norm, tier, canonical_village, canonical_pincode
  FROM tier3_resolved
),

svc_coverage AS (
  SELECT DISTINCT dc.coverage_type,
    LOWER(TRIM(dc.village)) AS village_norm, LOWER(TRIM(dc.pincode)) AS pincode_norm,
    CASE WHEN LOWER(TRIM(da.state)) LIKE 'gujarat%'  THEN 'gujarat'
         WHEN LOWER(TRIM(da.state)) LIKE 'maharash%' THEN 'maharashtra'
         WHEN LOWER(TRIM(da.state)) LIKE 'rajas%'    THEN 'rajasthan'
         WHEN LOWER(TRIM(da.state)) LIKE 'madhya%'   THEN 'madhya pradesh'
         WHEN LOWER(TRIM(da.state)) LIKE 'uttar%'    THEN 'uttar pradesh'
         ELSE LOWER(TRIM(da.state)) END AS state_norm,
    LOWER(TRIM(da.district)) AS district_norm, LOWER(TRIM(da.taluka)) AS taluka_norm,
    CONCAT(TRIM(ui.first_name),' ',TRIM(ui.last_name)) AS lmd_partner_name
  FROM `agrostar-data.prod_agroex_db_views.assignment_deliverycoverage` dc
  JOIN `agrostar-data.prod_agroex_db_views.assignment_deliveryarea` da ON da.id=dc.delivery_area_id
  JOIN `agrostar-data.prod_agroex_db_views.assignment_pickuplocationfranchisemapping` apl ON apl.id=da.pickuplocation_franchise_mapping_id
  JOIN `agrostar-data.prod_agroex_db_views.assignment_franchise` asf ON asf.id=apl.franchise_id
  JOIN `agrostar-data.prod_agroex_db_views.assignment_pickuplocation` pl ON pl.id=apl.pickuplocation_id
  JOIN `agrostar-data.prod_db_views.delivery_franchise` df ON df.id=asf.franchise_id
  JOIN `agrostar-data.prod_db_views.delivery_userinformation` ui ON ui.username=df.user_info_id
  WHERE da.is_active=1 AND dc.is_active=1 AND asf.is_active=1 AND pl.is_active=1
),

coverage_hits AS (
  SELECT ar.farmer_id, sv.lmd_partner_name, 1 AS cov_priority, ar.tier
  FROM all_resolved ar JOIN svc_coverage sv
    ON sv.coverage_type='village' AND sv.village_norm=ar.canonical_village AND sv.pincode_norm=ar.canonical_pincode
  WHERE ar.canonical_village IS NOT NULL
    AND ar.canonical_village NOT IN ('','na','n/a','nil','none','unknown','not available')
    AND LENGTH(ar.canonical_village)>=2
  UNION ALL
  SELECT ar.farmer_id, sv.lmd_partner_name, 2, ar.tier FROM all_resolved ar JOIN svc_coverage sv
    ON sv.coverage_type='taluka' AND sv.district_norm=ar.district_raw AND sv.taluka_norm=ar.taluka_raw
  UNION ALL
  SELECT ar.farmer_id, sv.lmd_partner_name, 3, ar.tier FROM all_resolved ar JOIN svc_coverage sv
    ON sv.coverage_type='pincode' AND sv.state_norm=ar.state_norm AND sv.pincode_norm=ar.canonical_pincode
),

best_lmd AS (
  SELECT farmer_id, lmd_partner_name FROM (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY farmer_id ORDER BY cov_priority ASC, tier ASC, lmd_partner_name ASC) AS rn
    FROM coverage_hits
  ) WHERE rn=1
),

farmer_bucket AS (
  SELECT ar.farmer_id,
    CASE WHEN MAX(CASE WHEN ch.farmer_id IS NOT NULL THEN 1 ELSE 0 END)=1 THEN 'Serviceable'
         WHEN MAX(CASE WHEN ar.tier IN (1,2) THEN 1 ELSE 0 END)=1 THEN 'Non Serviceable'
         ELSE 'Address Problem' END AS serviceability_bucket
  FROM all_resolved ar
  LEFT JOIN coverage_hits ch ON ch.farmer_id=ar.farmer_id
  GROUP BY ar.farmer_id
)

SELECT
  fb.farmer_id,
  CASE WHEN fb.serviceability_bucket='Serviceable' THEN 1 ELSE 0 END AS is_serviceable,
  lmd.lmd_partner_name
FROM farmer_bucket fb
LEFT JOIN best_lmd lmd ON lmd.farmer_id=fb.farmer_id
ORDER BY fb.farmer_id
```

**Adjust the `state_filter` CTE value** to switch states. To run for multiple states at once, replace the `state_filter` CTE join with an `IN (...)` filter on `state_norm` and add `state_norm` to all GROUP BY and PARTITION BY clauses.

---

### File-Based Serviceability Check (Local Python — No BQ Write Needed)

When given a file (Excel/CSV) with village, taluka, district, pincode columns, perform serviceability checks **entirely locally** — no BigQuery ingestion required.

**Script:** `/Users/darpan/Documents/claude code/DVS Analysis/serviceability_check.py`

**Approach:**
1. **Pull 2 reference tables from BQ** (read-only, via `google.cloud.bigquery` Python client — NOT MCP tools, which truncate at 3,000 rows):
   - **VM table (state-filtered):** `SELECT id, village, taluka, district, pin_code, is_archived, replaced_by_id FROM static_tables_views.csr_villageaddress WHERE LOWER(state) LIKE 'uttar%'` (~262K rows for UP)
   - **Coverage table (flattened, state-filtered):** The full serviceability join chain as a single SELECT returning `coverage_type, village, pincode, district, taluka, lmd_partner_name` with ALL `is_active=1` filters applied — filter to target state at source (~71K rows for UP)
2. **Python/pandas 3-tier matching:**
   - Normalize all fields: `LOWER(TRIM(...))`, pincode → `str(int(float(x))).zfill(6)` (handles float like `277216.0`)
   - Tier 1: pandas merge on (village+taluka+district+pincode) → resolve archived/replacement chain
   - Tier 2: pandas merge on (village+taluka+district, no pincode) on unresolved rows, keep ALL matches
   - Tier 3: raw village+pincode used directly against coverage
   - Coverage join: canonical (village+pincode) against coverage DataFrame
3. **Output:** New Excel with columns appended: `is_serviceable`, `lmd_partner_name`, `matched_via` (village/taluka/pincode), `vm_tier_used`, `canonical_village`, `canonical_pincode`

**Pincode normalization (CRITICAL for Excel inputs):**
```python
df['Pincode'] = df['Pincode'].apply(
    lambda x: str(int(float(x))).zfill(6) if pd.notna(x) and str(x).strip() not in ('', 'nan') else ''
)
```

**Null handling:**
- 1 null village row → goes to Tier 3 (raw fallback), likely non-serviceable
- Null pincode rows → Tier 1 will fail (no pincode to match), Tier 2 resolves if village+taluka+district exist

**CRITICAL — Coverage join key for village-level: `canonical_village + canonical_pincode`**
The `assignment_deliverycoverage` table indexes coverage by village + pincode. This is the canonical join key — do NOT substitute district or taluka. Validated June 2026: UP coverage pincodes are aligned with LGD VM pincodes for the vast majority of villages.

**CRITICAL — Must use full active LMD chain when fetching coverage:**
Coverage rows in `assignment_deliverycoverage` without an active franchise+pickup hub represent stale/historical assignments — the LMD is no longer operational. Always apply:
```
WHERE da.is_active=1 AND dc.is_active=1 AND asf.is_active=1 AND pl.is_active=1
```
Omitting `asf.is_active=1` or `pl.is_active=1` can inflate serviceable count by 5–14× (validated on the 15K Satya Mishra list: 95 serviceable with full filters vs 1,220 without LMD join at all).

**UP-specific data note:** As of June 2026, UP has coverage records ONLY of `coverage_type='village'` — there are no taluka-level or pincode-level coverage records for UP that pass the full active LMD filter. Taluka/pincode hits = 0 for all UP queries.

**Interpreting low serviceability % on target lists:**
A file of expansion-target villages (e.g. Satya Mishra's 15K list) will show very low serviceability (0.7% in June 2026) because these are precisely the villages OUTSIDE the current LMD network. Low % is the correct answer — it quantifies the expansion opportunity, not a query error.

---

### Coverage Reference Numbers (as of June 2026, 5 states)

| State | Total Villages | Serviceable | Coverage % |
|-------|---------------|-------------|------------|
| Gujarat | 19,145 | 13,205 | 69.0% |
| Uttar Pradesh | 1,10,630 | 71,252 | 64.4% |
| Maharashtra | 44,845 | 24,540 | 54.7% |
| Madhya Pradesh | 57,841 | 27,443 | 47.4% |
| Rajasthan | 51,603 | 24,286 | 47.1% |
| **5-state total** | **2,84,064** | **1,60,726** | **56.6%** |

**Data debt flag (UP):** 68,031 archived UP villages have no `replaced_by_id` — if live farmer addresses still map to these IDs, no serviceability resolution is possible.

---

### Serviceability × DVS Demand — Combined Analysis

To answer "how much of our unserviced demand can DVS capture if we expand coverage?":

```sql
-- Serviceability + DVS resolution overlap
SELECT
  CASE
    WHEN is_serviceable AND dvs_resolved = 'yes' THEN 'Serviceable + DVS Fulfilled'
    WHEN is_serviceable AND dvs_resolved = 'no'  THEN 'Serviceable + DVS Missed (FC)'
    WHEN NOT is_serviceable                       THEN 'Not Serviceable (LMD gap)'
    ELSE 'No TAT record'
  END AS segment,
  COUNT(DISTINCT sales_order_id) AS orders,
  ROUND(SUM(order_gmv), 0) AS gmv
FROM <farmer_orders_with_serviceability_and_tat>
GROUP BY 1
ORDER BY orders DESC
```

**Three actionable segments:**
1. **Serviceable + DVS Missed** → review `dvsResolutionReason` — partner gap, license, distance, or OCP
2. **Not Serviceable** → LMD expansion opportunity — present to logistics/Central Ops
3. **No TAT record** → routing engine bypass (~37% of B2C) — product/engineering issue

---

## Known Data Caveats

These were discovered through live testing — not in any schema documentation:

| Issue | Detail |
|---|---|
| `delivery_shippingpackage.order_id` join | Must join via `CAST(unicommerce_id AS STRING)`, NOT `sales_order_id`. Using `sales_order_id` silently returns 0 rows. |
| `CREATED` status missing from history | `order_management_orderhistorymeta` never has a `CREATED` row. First action SLA must use `order_management_order.created_on` as start time. |
| `WAITING_FOR_PARTNER_APPROVAL` orders | These have NO rows in `order_management_orderhistorymeta`. To count first-action-pending orders: LEFT JOIN history and filter `history.order_id IS NULL`. |
| ~37% of B2C demand has no `PromisedTAT` record | Orders created via CRM/support may bypass the DVS routing engine. DVS push rate should be computed only over orders WITH a TAT record, not total demand. |
| `isDeliveryViaStoreEnabled` & `servingTaluka` in institution | These fields exist in `galaxy_views.institution` at runtime but may not appear in BQ schema previews — they are in the underlying `galaxy_prod.institution` table. |
| `dvsResolutionReason` in PromisedTAT | Same as above — field exists at runtime but not in the view's formal schema. |
| `retail_store_code` empty string | FC-fulfilled orders can have `retail_store_code = ''` (empty string), not just NULL. Always check `IS NULL OR = ''` together — checking only `IS NULL` misclassifies some FC orders as store-fulfilled. |
| `invoiced_report` does NOT contain store orders | `pristine_wms_views.invoiced_report` only has FC-fulfilled orders. For store-fulfilled (DVS) GMV, always use `SUM(order_management_orderitem.total_price)`. Using `invoiced_report` for "total B2C sales" silently drops all DVS revenue. |
| Status exclusions — use exact values, not REGEXP | Correct exclusions: `unicommerce_status NOT IN ('FUTURE ORDER','CANCELLED','DISPUTED_ADDRESS')`, `status NOT IN ('MOB_APP_UNVERIFIED')`, `status/unicommerce_status NOT LIKE 'edited%'`. Do not use REGEXP_CONTAINS — it is approximate and may over-filter. |
| `initiating_source` case sensitivity | Always use `LOWER(initiating_source) NOT LIKE 'b2b%'` — the field value casing is inconsistent in the database. |
| `auto_restock_logs` only records failures | Absence of a log for a store does NOT mean restock was never attempted. Must cross-check with B2B orders to distinguish "succeeded" from "never triggered". |
| `auto_restock_logs.error_codes` format | Field is stored as `[CC17, FC19]` — must strip brackets and spaces with `REGEXP_REPLACE(error_codes, r'[\[\] ]', '')` before splitting on `,`. |
| `PENDING` status in orderhistorymeta | Intermediate status between order assignment and first action. Source = `USER_ACTION`, updated_by = `PARTNER`. Means store has seen the order but not yet acted. Not previously documented in schema. |
| `order_management_ordermetadata` timestamps | `order_delivery_date`, `ready_to_ship_time`, `order_cut_off_time` are Unix milliseconds — convert with `TIMESTAMP_MILLIS(field)`. Join: `ordermetadata.order_id` = `order_management_order.sales_order_id`. |
| `csr_shippingaddress.latitude/longitude` is NULL | These fields are populated for only ~0.5% of records. Never use them for distance calculations. Use `static_tables.csr_villageaddress` (filtered `is_archived = 0`) joined on village + district + taluka to get farmer coordinates. |
| `RADIANS()` not available in BigQuery | BigQuery does not expose the `RADIANS()` function. Use inline conversion: `x * 3.14159265358979 / 180`. Also wrap `ACOS()` with `LEAST(1.0, ...)` to guard floating-point errors. |
| `order_type = 'OFFLINE-ORDER'` in B2C demand | `order_type` can be `'OFFLINE-ORDER'` for offline/saathi-side orders. These must be excluded from B2C demand analysis with `LOWER(COALESCE(order_type, '')) NOT LIKE '%offline%'` — they are not captured by the standard `initiating_source` B2B/B2C filter alone. |
| LMD hold status in package history is `'hold'` (lowercase) | `delivery_shippingpackagestatushistory.delivery_status = 'hold'` — NOT `'HOLD_BY_LMD'`. That status only exists in `order_management_orderhistorymeta`. Querying package history for `'HOLD_BY_LMD'` returns 0 rows. |
| LMD hold reason table — use `prod_agroex_db_views.delivery_localisedstring` | `delivery_shippingpackagestatushistory.reason` is a UUID. Decode via `prod_agroex_db_views.delivery_localisedstring` on `string_id_id = reason`, filter `language = 'en'`. Do NOT use `prod_db_views.delivery_applicationstring` — it is incomplete and misses key reasons including "Inventory not available at Store". |
| `delivery_shippingpackagestatushistory` has ~5x duplicate rows | The same event appears multiple times per package per status. Always `SELECT DISTINCT package_id, reason` (or equivalent) when counting hold events — raw row counts are inflated ~5x. |
| `RETURNED` count can exceed `RETURNED_BY_LMD` count | Many RTO orders skip `RETURNED_BY_LMD` and go directly from `RETURN_IN_TRANSIT` → `RETURNED`. Never assume RETURNED_BY_LMD → RETURNED is the only path. To measure SOP compliance: count orders where `RETURNED` exists but `RETURNED_BY_LMD` does not. |
| Serviceability — active franchise ≠ serviceable | `delivery_franchise.is_active = 1` and `assignment_franchise.is_active = 1` being true does NOT mean a farmer is serviceable. The pickup hub (`assignment_pickuplocation.is_active`) must ALSO be `1`. Always join to `assignment_pickuplocation` and filter `pl.is_active = 1` — a deactivated hub means zero physical operations. |
| Assignment tables are in `prod_agroex_db_views` | `assignment_deliverycoverage`, `assignment_deliveryarea`, `assignment_pickuplocationfranchisemapping`, `assignment_franchise`, `assignment_pickuplocation` are all in `prod_agroex_db_views` — NOT `prod_db_views`. Using `prod_db_views` returns table-not-found errors. |
| `assignment_pickuplocationfranchisemapping` join direction | Join as `apl.id = da.pickuplocation_franchise_mapping_id` — NOT `apl.delivery_area_id = da.id` (that column does not exist on the mapping table). |
| `assignment_pickuplocationfranchisemapping` has no `is_active` | This table has no `is_active` column — do not filter on it. The active gate is `assignment_pickuplocation.is_active = 1`. |
| `WITH` + comment before first CTE causes syntax error | In BigQuery, placing a `-- comment` between `WITH` and the first CTE name causes `"Unexpected identifier"` syntax error. Never put comments between `WITH` and `cte_name AS (`. Put comments inside the CTE body or remove them. |
| `REGEXP_CONTAINS(x, r'^...')` inside CASE causes syntax error | Raw string literals `r'^gujarat'` inside `CASE/WHEN` blocks cause `"Expected keyword END but got identifier"`. Use `LOWER(TRIM(x)) LIKE 'gujarat%'` instead — same logic, no parser issues. |
| Serviceability village match = `village + pincode` only | Do NOT join on taluka or state for village-level coverage matches. The `assignment_deliverycoverage` table stores village + pincode as the key. Adding taluka/state over-constrains and causes false negatives due to spelling differences between source tables. |
| Serviceability taluka match requires district | Taluka match must include district: `state + district + taluka`. Omitting district causes false positives — same taluka name exists in multiple districts of the same state. |
| `dwh_views.farmer_profile_master` is the lifetime farmer base | Use this as the starting point for any farmer-level analysis. Contains profile address (village, taluka, district, state, pin_code). For transacting farmers, always prefer `csr_shippingaddress` (from orders) over profile address — it's more current. |
| Profile state can be blank for transacting farmers | `farmer_profile_master.profile_state` can be NULL/empty even when the farmer has valid shipping addresses in `csr_shippingaddress`. For display/grouping, fall back to the shipping address state: `COALESCE(NULLIF(INITCAP(TRIM(profile_state)), ''), INITCAP(MAX(a.state_norm)))`. |
| Address quality — bad values beyond NULL | Addresses can be bad without being NULL: `'na'`, `'n/a'`, `'nil'`, `'none'`, `'unknown'`, single characters, or pincodes that aren't 6 digits. Always check `LENGTH(TRIM(field)) < 2` and `IN ('', 'na', 'n/a', 'nil', 'none', 'unknown')` in addition to `IS NULL`. Non-serviceable farmers with dirty addresses are "Address Problem" not "Genuine Coverage Gap". |
| Bulk farmer serviceability from a file — use UNNEST of farmer_id + village_id | When checking serviceability for a list of farmers from an Excel file that has LGD village IDs (from `static_tables_views.csr_villageaddress`), use `UNNEST([STRUCT(farmer_id, village_id), ...])` + join to village master for canonical addresses. This is more accurate than pulling raw addresses from `csr_shippingaddress`. Keep UNNEST payload under ~700KB (BQ query limit is 1MB). |
| `csr_shippingaddress.pin_code` is often empty or wrong | `pin_code` in `csr_shippingaddress` is free-text typed by CSR/farmer — frequently empty or has the wrong pincode vs. the LGD-canonical pincode in `csr_villageaddress`. A strict 5-field VM join silently drops these addresses. **Always use the 3-Tier algorithm** (Tier 2 drops pincode from VM join, letting VM supply the correct canonical pincode). In UP, 10,112 farmers were incorrectly non-serviceable with 5-field join; Tier 2 recovered them all. |
| File-based serviceability — do NOT ingest to BQ | For Excel/CSV inputs (village, taluka, district, pincode), pull the VM and coverage tables from BQ locally and process in Python/pandas. Do NOT attempt to upload files to BQ — use the local Python approach documented in the "File-Based Serviceability Check" section. |

---

## Order Lookup: FC vs DVS Fulfillment

Given a **farmer mobile number** or **order ID**, identify fulfillment type, FC reason, or DVS partner.

### Step 1 — Resolve input to order(s)

**If mobile number given:** look up via `prod_db.order_management_order.notification_mobile` (unencrypted in prod_db, encrypted in prod_db_views — always use prod_db for mobile lookup):
```sql
SELECT sales_order_id, cart_id, created_on, status, unicommerce_status,
  retail_store_code, grand_total, initiating_source
FROM `agrostar-data.prod_db.order_management_order`
WHERE notification_mobile = '<mobile>'
  AND LOWER(initiating_source) NOT LIKE 'b2b%'
  AND unicommerce_status NOT IN ('FUTURE ORDER','CANCELLED','DISPUTED_ADDRESS')
  AND status NOT IN ('MOB_APP_UNVERIFIED')
  AND status NOT LIKE 'edited%'
  AND unicommerce_status NOT LIKE 'edited%'
ORDER BY created_on DESC
LIMIT 10
```

**If order ID given:** use directly — `WHERE sales_order_id = <id>` on `prod_db_views.order_management_order`.

---

### Step 2 — Determine fulfillment type

```sql
CASE
  WHEN retail_store_code IS NULL OR retail_store_code = '' THEN 'FC'
  ELSE 'DVS'
END AS fulfillment_type
```

---

### Step 3a — If FC: find DVS routing reason from PromisedTAT

```sql
SELECT
  o.sales_order_id,
  DATE(o.created_on) AS order_date,
  o.status,
  o.unicommerce_status,
  o.grand_total,
  'FC' AS fulfillment_type,
  COALESCE(t.dvsResolutionReason, 'NO_TAT_RECORD') AS dvs_routing_reason,
  t.shippingAddress_taluka,
  t.shippingAddress_district,
  t.shippingAddress_state,
  r.partner_id AS rerouted_from_store,
  r.reason_for_routing AS reroute_reason
FROM `agrostar-data.prod_db_views.order_management_order` o
LEFT JOIN (
  SELECT cartId, dvsResolutionReason, shippingAddress_taluka,
    shippingAddress_district, shippingAddress_state,
    ROW_NUMBER() OVER (PARTITION BY cartId ORDER BY createdOn DESC) AS rn
  FROM `agrostar-data.prod_db_views.PromisedTAT`
) t ON t.cartId = o.cart_id AND t.rn = 1
LEFT JOIN (
  SELECT order_id, partner_id, reason_for_routing,
    ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY id DESC) AS rn
  FROM `agrostar-data.prod_db_views.order_management_orderreroutinglogs`
) r ON r.order_id = o.sales_order_id AND r.rn = 1
WHERE o.sales_order_id IN (<order_ids>)
  AND (o.retail_store_code IS NULL OR o.retail_store_code = '')
```

**Decode `dvsResolutionReason`:**

| Pattern in reason | Meaning |
|---|---|
| `resolved-yes` | System pushed to DVS but store re-routed to FC — check `rerouted_from_store` |
| `resolved-no_restricted_skus_for_dvs_resolution` | SKUs in this order are flagged as DVS-ineligible |
| `resolved-no_clearance_sales_applied` | Order contains clearance sale items |
| `no_dehlivery` | No LMD partner available for this area |
| `no_license` | No DVS partner with required product license |
| `no_distance` | Farmer too far from nearest DVS store |
| `no_taluka` | Farmer's taluka not in any partner's serving area |
| `NO_TAT_RECORD` | Order bypassed DVS routing engine (CRM/support orders) — ~37% of B2C demand |

---

### Step 3b — If DVS: find fulfilling partner name

```sql
WITH store_info AS (
  SELECT reference_customer_id, name AS store_name, partner_name,
    address_state, address_district, address_taluka,
    ROW_NUMBER() OVER (PARTITION BY reference_customer_id ORDER BY created_on DESC) AS rn
  FROM `agrostar-data.galaxy_views.institution`
)
SELECT
  o.sales_order_id,
  DATE(o.created_on) AS order_date,
  o.status,
  o.unicommerce_status,
  o.retail_store_code,
  s.store_name,
  s.partner_name,
  s.address_state,
  s.address_district,
  s.address_taluka,
  o.grand_total
FROM `agrostar-data.prod_db_views.order_management_order` o
LEFT JOIN store_info s
  ON CAST(o.retail_store_code AS INTEGER) = s.reference_customer_id AND s.rn = 1
WHERE o.sales_order_id IN (<order_ids>)
  AND o.retail_store_code IS NOT NULL AND o.retail_store_code != ''
```

---

### Output format for order lookup

Always present as a single table per order:

| Field | Value |
|---|---|
| Order ID | `<id>` |
| Date | `<date>` |
| Status | `<status>` |
| GMV | `₹<amount>` |
| Fulfillment | FC / DVS |
| Reason (if FC) | Decoded reason from table above |
| Partner (if DVS) | Store name + partner name + taluka |

Then a one-line "So what?" — is this expected behavior or worth escalating?

---

## Section 12: Lifetime Farmer Serviceability × Revenue Analysis

**Purpose:** Measure what % of lifetime B2C revenue falls within serviceable LMD areas — proving (or disproving) that LMD coverage is well-placed relative to where revenue actually comes from.

**Core hypothesis:** Farmer serviceability % (headcount) can look low, but if the serviceable farmers are the high-value transacting ones, revenue serviceability % will be significantly higher — confirming the LMD footprint is commercially well-placed.

**Validated finding (June 2026):** Revenue serviceability (63.1%) consistently outpaces farmer serviceability (54.2%) across all years. Gap widens to +5–7pp in recent years. Your hypothesis is confirmed.

---

### Two Independent Tables

#### Table 1 — Transacting Farmers

**Universe:** Farmers with at least 1 B2C order (non-offline, non-B2B)
**Year:** Calendar year of each order's `created_on` (same farmer can appear in multiple years)
**Revenue:** `grand_total` from `order_management_order` for that year's orders
**Serviceability:** Farmer-level flag — if ANY shipping address across ALL their orders is serviceable → farmer is Serviceable (lifetime flag, applies to all years and all revenue)
**GMV source:** `order_management_order.grand_total` (NOT `order_management_orderitem` — this is a farmer-level analysis, not DVS store analysis)

**B2C filter (mandatory):**
```sql
LOWER(initiating_source) NOT LIKE 'b2b%'
AND unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
AND status NOT IN ('MOB_APP_UNVERIFIED')
AND status NOT LIKE 'edited%'
AND unicommerce_status NOT LIKE 'edited%'
AND LOWER(COALESCE(order_type, '')) NOT LIKE '%offline%'
AND grand_total < 100000000  -- CRITICAL: exclude corrupt orders (12 orders in 2019 had ~₹10,606 Cr each due to data error)
```

**Output columns:** `year | transacting_farmers | serviceable | non_serviceable | address_problem | transacting_revenue | serviceable_revenue | non_serviceable_revenue | address_problem_revenue | farmer_serviceability_pct | revenue_serviceability_pct`

**Serviceability rule:** `MAX(any address serviceable) = 1 → Serviceable` else if `MAX(any address clean) = 1 → Non Serviceable` else `Address Problem`

---

#### Table 2 — Non-Transacting Farmers

**Universe:** Farmers in `dwh_views.farmer_profile_master` (is_archived = 0) with no B2C orders
**Year:** `EXTRACT(YEAR FROM profile_created_date)`
**Serviceability:** Based on profile address (`state`, `district`, `taluka`, `pin_code`) — **no village column exists in farmer_profile_master**
**No revenue columns** — these farmers never purchased

**Key finding:** 60.6% of non-transacting farmers have NULL/missing address fields (state/district/taluka/pincode) — these are farmers who registered with just a phone number. This is genuine data quality, not a query bug. Only 39.4% pass the address quality check.

**Output columns:** `year | non_transacting_farmers | serviceable | non_serviceable | address_problem | farmer_serviceability_pct`

---

### Serviceability Flag Logic (Farmer Level)

Priority order — highest wins:
1. **Serviceable** — at least 1 address matches any active coverage record (village, taluka, or pincode)
2. **Non Serviceable** — no serviceable address, but at least 1 address is clean (valid state/district/taluka/pincode)
3. **Address Problem** — no clean address found anywhere

**Critical rule for transacting farmers:** Serviceability is computed ONCE across ALL shipping addresses a farmer has ever used. If any address is serviceable → the farmer is Serviceable, and ALL their revenue across ALL years is Serviceable Revenue. Do not re-evaluate per year.

---

### Core Query — Table 1 (Transacting Farmers)

Two fixes vs. original: (1) village removed from address quality gate (4 fields only: taluka+district+state+pincode), (2) village master resolution via `static_tables_views.csr_villageaddress` for canonical village+pincode matching.

```sql
WITH
b2c_orders AS (
  SELECT
    owner_id            AS farmer_id,
    shipping_address_id,
    COALESCE(grand_total, 0) AS grand_total,
    EXTRACT(YEAR FROM created_on) AS order_year
  FROM `agrostar-data.prod_db_views.order_management_order`
  WHERE LOWER(initiating_source) NOT LIKE 'b2b%'
    AND unicommerce_status NOT IN ('FUTURE ORDER','CANCELLED','DISPUTED_ADDRESS')
    AND status             NOT IN ('MOB_APP_UNVERIFIED')
    AND status             NOT LIKE 'edited%'
    AND unicommerce_status NOT LIKE 'edited%'
    AND LOWER(COALESCE(order_type,'')) NOT LIKE '%offline%'
    AND owner_id IS NOT NULL
    AND shipping_address_id IS NOT NULL
    AND grand_total < 100000000
),

-- One row per (farmer, unique shipping address)
raw_addresses AS (
  SELECT DISTINCT
    o.farmer_id,
    LOWER(TRIM(sa.village))  AS village_raw,
    LOWER(TRIM(sa.taluka))   AS taluka_raw,
    LOWER(TRIM(sa.district)) AS district_raw,
    LOWER(TRIM(sa.pin_code)) AS pincode_raw,
    CASE
      WHEN LOWER(TRIM(sa.state)) LIKE 'gujarat%'  THEN 'gujarat'
      WHEN LOWER(TRIM(sa.state)) LIKE 'maharash%' THEN 'maharashtra'
      WHEN LOWER(TRIM(sa.state)) LIKE 'rajas%'    THEN 'rajasthan'
      WHEN LOWER(TRIM(sa.state)) LIKE 'madhya%'   THEN 'madhya pradesh'
      WHEN LOWER(TRIM(sa.state)) LIKE 'uttar%'    THEN 'uttar pradesh'
      ELSE LOWER(TRIM(sa.state))
    END AS state_norm,
    -- 4-field quality gate: village NOT required
    CASE
      WHEN sa.taluka   IS NULL OR LOWER(TRIM(sa.taluka))   IN ('','na','n/a','nil','none','unknown','not available') OR LENGTH(TRIM(sa.taluka))   < 2 THEN FALSE
      WHEN sa.district IS NULL OR LOWER(TRIM(sa.district)) IN ('','na','n/a','nil','none','unknown','not available') OR LENGTH(TRIM(sa.district)) < 2 THEN FALSE
      WHEN sa.state    IS NULL OR LOWER(TRIM(sa.state))    IN ('','na','n/a','nil','none','unknown','not available') OR LENGTH(TRIM(sa.state))    < 2 THEN FALSE
      WHEN sa.pin_code IS NULL OR NOT REGEXP_CONTAINS(TRIM(sa.pin_code), r'^\d{6}$') THEN FALSE
      ELSE TRUE
    END AS is_address_clean
  FROM b2c_orders o
  JOIN `agrostar-data.prod_db_views.csr_shippingaddress` sa ON sa.id = o.shipping_address_id
),

-- Village master (LGD canonical): `static_tables_views.csr_villageaddress`
vm AS (
  SELECT
    id,
    LOWER(TRIM(village))  AS village_norm,
    LOWER(TRIM(taluka))   AS taluka_norm,
    LOWER(TRIM(district)) AS district_norm,
    LOWER(TRIM(pin_code)) AS pincode_norm,
    CASE
      WHEN LOWER(TRIM(state)) LIKE 'gujarat%'  THEN 'gujarat'
      WHEN LOWER(TRIM(state)) LIKE 'maharash%' THEN 'maharashtra'
      WHEN LOWER(TRIM(state)) LIKE 'rajas%'    THEN 'rajasthan'
      WHEN LOWER(TRIM(state)) LIKE 'madhya%'   THEN 'madhya pradesh'
      WHEN LOWER(TRIM(state)) LIKE 'uttar%'    THEN 'uttar pradesh'
      ELSE LOWER(TRIM(state))
    END AS state_norm,
    is_archived,
    replaced_by_id
  FROM `agrostar-data.static_tables_views.csr_villageaddress`
),

-- Best VM match per unique address: non-archived > archived+replacement > retired > no-match
addr_vm_match AS (
  SELECT * FROM (
    SELECT
      ra.farmer_id,
      ra.village_raw, ra.taluka_raw, ra.district_raw, ra.pincode_raw, ra.state_norm,
      ra.is_address_clean,
      vm.id          AS vm_id,
      vm.is_archived AS vm_is_archived,
      vm.replaced_by_id,
      ROW_NUMBER() OVER (
        PARTITION BY ra.farmer_id, ra.village_raw, ra.taluka_raw, ra.district_raw, ra.pincode_raw, ra.state_norm
        ORDER BY
          CASE WHEN vm.is_archived = 0                                    THEN 1
               WHEN vm.is_archived = 1 AND vm.replaced_by_id IS NOT NULL THEN 2
               WHEN vm.is_archived = 1 AND vm.replaced_by_id IS NULL     THEN 3
               ELSE 4 END ASC,
          vm.id ASC NULLS LAST
      ) AS rn
    FROM raw_addresses ra
    LEFT JOIN vm
      ON  vm.village_norm  = ra.village_raw
      AND vm.taluka_norm   = ra.taluka_raw
      AND vm.district_norm = ra.district_raw
      AND vm.pincode_norm  = ra.pincode_raw
      AND vm.state_norm    = ra.state_norm
  )
  WHERE rn = 1
),

-- Canonical village+pincode: active VM → archived-with-replacement → raw fallback
resolved_addresses AS (
  SELECT
    avm.farmer_id,
    avm.taluka_raw, avm.district_raw, avm.pincode_raw, avm.state_norm,
    avm.is_address_clean,
    CASE
      WHEN avm.vm_id IS NULL                                            THEN avm.village_raw
      WHEN avm.vm_is_archived = 0                                       THEN vm1.village_norm
      WHEN avm.vm_is_archived = 1 AND avm.replaced_by_id IS NOT NULL   THEN vm2.village_norm
      ELSE avm.village_raw
    END AS canonical_village,
    CASE
      WHEN avm.vm_id IS NULL                                            THEN avm.pincode_raw
      WHEN avm.vm_is_archived = 0                                       THEN vm1.pincode_norm
      WHEN avm.vm_is_archived = 1 AND avm.replaced_by_id IS NOT NULL   THEN vm2.pincode_norm
      ELSE avm.pincode_raw
    END AS canonical_pincode
  FROM addr_vm_match avm
  LEFT JOIN vm vm1 ON vm1.id = avm.vm_id
  LEFT JOIN vm vm2 ON vm2.id = avm.replaced_by_id
),

svc_coverage AS (
  SELECT DISTINCT
    dc.coverage_type,
    LOWER(TRIM(dc.village))  AS village_norm,
    LOWER(TRIM(dc.pincode))  AS pincode_norm,
    CASE
      WHEN LOWER(TRIM(da.state)) LIKE 'gujarat%'  THEN 'gujarat'
      WHEN LOWER(TRIM(da.state)) LIKE 'maharash%' THEN 'maharashtra'
      WHEN LOWER(TRIM(da.state)) LIKE 'rajas%'    THEN 'rajasthan'
      WHEN LOWER(TRIM(da.state)) LIKE 'madhya%'   THEN 'madhya pradesh'
      WHEN LOWER(TRIM(da.state)) LIKE 'uttar%'    THEN 'uttar pradesh'
      ELSE LOWER(TRIM(da.state))
    END AS state_norm,
    LOWER(TRIM(da.district)) AS district_norm,
    LOWER(TRIM(da.taluka))   AS taluka_norm
  FROM `agrostar-data.prod_agroex_db_views.assignment_deliverycoverage` dc
  JOIN `agrostar-data.prod_agroex_db_views.assignment_deliveryarea` da
    ON da.id = dc.delivery_area_id
  JOIN `agrostar-data.prod_agroex_db_views.assignment_pickuplocationfranchisemapping` apl
    ON apl.id = da.pickuplocation_franchise_mapping_id
  JOIN `agrostar-data.prod_agroex_db_views.assignment_franchise` asf
    ON asf.id = apl.franchise_id
  JOIN `agrostar-data.prod_agroex_db_views.assignment_pickuplocation` pl
    ON pl.id = apl.pickuplocation_id
  WHERE da.is_active = 1 AND dc.is_active = 1 AND asf.is_active = 1 AND pl.is_active = 1
),

serviceable_farmers AS (
  -- Village: canonical name+pincode from VM resolution
  SELECT DISTINCT ra.farmer_id FROM resolved_addresses ra
  JOIN svc_coverage sv
    ON  sv.coverage_type = 'village'
    AND sv.village_norm  = ra.canonical_village
    AND sv.pincode_norm  = ra.canonical_pincode
  WHERE ra.canonical_village IS NOT NULL
    AND ra.canonical_village NOT IN ('','na','n/a','nil','none','unknown','not available')
    AND LENGTH(ra.canonical_village) >= 2
  UNION DISTINCT
  -- Taluka: state + district + taluka (raw)
  SELECT DISTINCT ra.farmer_id FROM resolved_addresses ra
  JOIN svc_coverage sv
    ON  sv.coverage_type = 'taluka'
    AND sv.state_norm    = ra.state_norm
    AND sv.district_norm = ra.district_raw
    AND sv.taluka_norm   = ra.taluka_raw
  UNION DISTINCT
  -- Pincode: state + pincode
  SELECT DISTINCT ra.farmer_id FROM resolved_addresses ra
  JOIN svc_coverage sv
    ON  sv.coverage_type = 'pincode'
    AND sv.state_norm    = ra.state_norm
    AND sv.pincode_norm  = ra.pincode_raw
),

farmer_bucket AS (
  SELECT
    ra.farmer_id,
    CASE
      WHEN MAX(CASE WHEN sf.farmer_id IS NOT NULL THEN 1 ELSE 0 END) = 1 THEN 'Serviceable'
      WHEN MAX(CASE WHEN ra.is_address_clean THEN 1 ELSE 0 END) = 1     THEN 'Non Serviceable'
      ELSE 'Address Problem'
    END AS serviceability_bucket
  FROM resolved_addresses ra
  LEFT JOIN serviceable_farmers sf ON sf.farmer_id = ra.farmer_id
  GROUP BY ra.farmer_id
),

yearly_gmv AS (
  SELECT farmer_id, order_year, SUM(grand_total) AS year_gmv
  FROM b2c_orders
  GROUP BY farmer_id, order_year
),

yearly_data AS (
  SELECT yg.order_year AS year, yg.farmer_id, fb.serviceability_bucket, yg.year_gmv
  FROM yearly_gmv yg
  JOIN farmer_bucket fb ON fb.farmer_id = yg.farmer_id
)

SELECT
  CAST(year AS STRING)                                                                          AS year,
  COUNT(DISTINCT farmer_id)                                                                     AS transacting_farmers,
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Serviceable'     THEN farmer_id END)       AS serviceable,
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Non Serviceable' THEN farmer_id END)       AS non_serviceable,
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Address Problem' THEN farmer_id END)       AS address_problem,
  ROUND(SUM(year_gmv), 0)                                                                      AS transacting_revenue,
  ROUND(SUM(CASE WHEN serviceability_bucket = 'Serviceable'     THEN year_gmv END), 0)        AS serviceable_revenue,
  ROUND(SUM(CASE WHEN serviceability_bucket = 'Non Serviceable' THEN year_gmv END), 0)        AS non_serviceable_revenue,
  ROUND(SUM(CASE WHEN serviceability_bucket = 'Address Problem' THEN year_gmv END), 0)        AS address_problem_revenue,
  ROUND(100.0 * COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Serviceable' THEN farmer_id END)
              / COUNT(DISTINCT farmer_id), 1)                                                  AS farmer_serviceability_pct,
  ROUND(100.0 * SUM(CASE WHEN serviceability_bucket = 'Serviceable' THEN year_gmv END)
              / NULLIF(SUM(year_gmv), 0), 1)                                                  AS revenue_serviceability_pct
FROM yearly_data
GROUP BY year
UNION ALL
SELECT 'Total',
  COUNT(DISTINCT farmer_id),
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Serviceable'     THEN farmer_id END),
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Non Serviceable' THEN farmer_id END),
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Address Problem' THEN farmer_id END),
  ROUND(SUM(year_gmv), 0),
  ROUND(SUM(CASE WHEN serviceability_bucket = 'Serviceable'     THEN year_gmv END), 0),
  ROUND(SUM(CASE WHEN serviceability_bucket = 'Non Serviceable' THEN year_gmv END), 0),
  ROUND(SUM(CASE WHEN serviceability_bucket = 'Address Problem' THEN year_gmv END), 0),
  ROUND(100.0 * COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Serviceable' THEN farmer_id END)
              / COUNT(DISTINCT farmer_id), 1),
  ROUND(100.0 * SUM(CASE WHEN serviceability_bucket = 'Serviceable' THEN year_gmv END)
              / NULLIF(SUM(year_gmv), 0), 1)
FROM yearly_data
ORDER BY CASE WHEN year = 'Total' THEN '9999' ELSE year END
```

**Scan cost:** ~2.01 GB

---

### Core Query — Table 2 (Non-Transacting Farmers)

Two fixes vs. original: (1) `fp.village` column added (confirmed exists in `farmer_profile_master`), (2) village master resolution + village-level coverage check added. Address quality gate was already 4 fields — unchanged.

```sql
WITH
transacting_farmers AS (
  SELECT DISTINCT owner_id AS farmer_id
  FROM `agrostar-data.prod_db_views.order_management_order`
  WHERE LOWER(initiating_source) NOT LIKE 'b2b%'
    AND unicommerce_status NOT IN ('FUTURE ORDER','CANCELLED','DISPUTED_ADDRESS')
    AND status             NOT IN ('MOB_APP_UNVERIFIED')
    AND status             NOT LIKE 'edited%'
    AND unicommerce_status NOT LIKE 'edited%'
    AND LOWER(COALESCE(order_type,'')) NOT LIKE '%offline%'
    AND owner_id IS NOT NULL
),

non_transacting AS (
  SELECT
    fp.farmer_id,
    EXTRACT(YEAR FROM fp.profile_created_date) AS creation_year,
    LOWER(TRIM(fp.village))  AS village_raw,
    LOWER(TRIM(fp.taluka))   AS taluka_raw,
    LOWER(TRIM(fp.district)) AS district_raw,
    LOWER(TRIM(fp.pin_code)) AS pincode_raw,
    CASE
      WHEN LOWER(TRIM(fp.state)) LIKE 'gujarat%'  THEN 'gujarat'
      WHEN LOWER(TRIM(fp.state)) LIKE 'maharash%' THEN 'maharashtra'
      WHEN LOWER(TRIM(fp.state)) LIKE 'rajas%'    THEN 'rajasthan'
      WHEN LOWER(TRIM(fp.state)) LIKE 'madhya%'   THEN 'madhya pradesh'
      WHEN LOWER(TRIM(fp.state)) LIKE 'uttar%'    THEN 'uttar pradesh'
      ELSE LOWER(TRIM(fp.state))
    END AS state_norm,
    -- 4-field quality gate (unchanged — village NOT required)
    CASE
      WHEN fp.taluka   IS NULL OR LOWER(TRIM(fp.taluka))   IN ('','na','n/a','nil','none','unknown','not available') OR LENGTH(TRIM(fp.taluka))   < 2 THEN FALSE
      WHEN fp.district IS NULL OR LOWER(TRIM(fp.district)) IN ('','na','n/a','nil','none','unknown','not available') OR LENGTH(TRIM(fp.district)) < 2 THEN FALSE
      WHEN fp.state    IS NULL OR LOWER(TRIM(fp.state))    IN ('','na','n/a','nil','none','unknown','not available') OR LENGTH(TRIM(fp.state))    < 2 THEN FALSE
      WHEN fp.pin_code IS NULL OR NOT REGEXP_CONTAINS(TRIM(fp.pin_code), r'^\d{6}$') THEN FALSE
      ELSE TRUE
    END AS is_address_clean
  FROM `agrostar-data.dwh_views.farmer_profile_master` fp
  LEFT JOIN transacting_farmers txn ON txn.farmer_id = fp.farmer_id
  WHERE txn.farmer_id IS NULL
    AND fp.profile_created_date IS NOT NULL
    AND fp.is_archived = 0
),

vm AS (
  SELECT
    id,
    LOWER(TRIM(village))  AS village_norm,
    LOWER(TRIM(taluka))   AS taluka_norm,
    LOWER(TRIM(district)) AS district_norm,
    LOWER(TRIM(pin_code)) AS pincode_norm,
    CASE
      WHEN LOWER(TRIM(state)) LIKE 'gujarat%'  THEN 'gujarat'
      WHEN LOWER(TRIM(state)) LIKE 'maharash%' THEN 'maharashtra'
      WHEN LOWER(TRIM(state)) LIKE 'rajas%'    THEN 'rajasthan'
      WHEN LOWER(TRIM(state)) LIKE 'madhya%'   THEN 'madhya pradesh'
      WHEN LOWER(TRIM(state)) LIKE 'uttar%'    THEN 'uttar pradesh'
      ELSE LOWER(TRIM(state))
    END AS state_norm,
    is_archived,
    replaced_by_id
  FROM `agrostar-data.static_tables_views.csr_villageaddress`
),

-- One address per farmer; only attempt VM match when village is non-empty
addr_vm_match AS (
  SELECT * FROM (
    SELECT
      nt.farmer_id, nt.creation_year,
      nt.village_raw, nt.taluka_raw, nt.district_raw, nt.pincode_raw, nt.state_norm,
      nt.is_address_clean,
      vm.id          AS vm_id,
      vm.is_archived AS vm_is_archived,
      vm.replaced_by_id,
      ROW_NUMBER() OVER (
        PARTITION BY nt.farmer_id
        ORDER BY
          CASE WHEN vm.is_archived = 0                                    THEN 1
               WHEN vm.is_archived = 1 AND vm.replaced_by_id IS NOT NULL THEN 2
               WHEN vm.is_archived = 1 AND vm.replaced_by_id IS NULL     THEN 3
               ELSE 4 END ASC,
          vm.id ASC NULLS LAST
      ) AS rn
    FROM non_transacting nt
    LEFT JOIN vm
      ON  vm.village_norm  = nt.village_raw
      AND vm.taluka_norm   = nt.taluka_raw
      AND vm.district_norm = nt.district_raw
      AND vm.pincode_norm  = nt.pincode_raw
      AND vm.state_norm    = nt.state_norm
      AND nt.village_raw IS NOT NULL
      AND nt.village_raw NOT IN ('','na','n/a','nil','none','unknown','not available')
      AND LENGTH(nt.village_raw) >= 2
  )
  WHERE rn = 1
),

resolved_addresses AS (
  SELECT
    avm.farmer_id, avm.creation_year,
    avm.taluka_raw, avm.district_raw, avm.pincode_raw, avm.state_norm,
    avm.is_address_clean,
    CASE
      WHEN avm.vm_id IS NULL                                            THEN avm.village_raw
      WHEN avm.vm_is_archived = 0                                       THEN vm1.village_norm
      WHEN avm.vm_is_archived = 1 AND avm.replaced_by_id IS NOT NULL   THEN vm2.village_norm
      ELSE avm.village_raw
    END AS canonical_village,
    CASE
      WHEN avm.vm_id IS NULL                                            THEN avm.pincode_raw
      WHEN avm.vm_is_archived = 0                                       THEN vm1.pincode_norm
      WHEN avm.vm_is_archived = 1 AND avm.replaced_by_id IS NOT NULL   THEN vm2.pincode_norm
      ELSE avm.pincode_raw
    END AS canonical_pincode
  FROM addr_vm_match avm
  LEFT JOIN vm vm1 ON vm1.id = avm.vm_id
  LEFT JOIN vm vm2 ON vm2.id = avm.replaced_by_id
),

svc_coverage AS (
  SELECT DISTINCT
    dc.coverage_type,
    LOWER(TRIM(dc.village))  AS village_norm,
    LOWER(TRIM(dc.pincode))  AS pincode_norm,
    CASE
      WHEN LOWER(TRIM(da.state)) LIKE 'gujarat%'  THEN 'gujarat'
      WHEN LOWER(TRIM(da.state)) LIKE 'maharash%' THEN 'maharashtra'
      WHEN LOWER(TRIM(da.state)) LIKE 'rajas%'    THEN 'rajasthan'
      WHEN LOWER(TRIM(da.state)) LIKE 'madhya%'   THEN 'madhya pradesh'
      WHEN LOWER(TRIM(da.state)) LIKE 'uttar%'    THEN 'uttar pradesh'
      ELSE LOWER(TRIM(da.state))
    END AS state_norm,
    LOWER(TRIM(da.district)) AS district_norm,
    LOWER(TRIM(da.taluka))   AS taluka_norm
  FROM `agrostar-data.prod_agroex_db_views.assignment_deliverycoverage` dc
  JOIN `agrostar-data.prod_agroex_db_views.assignment_deliveryarea` da
    ON da.id = dc.delivery_area_id
  JOIN `agrostar-data.prod_agroex_db_views.assignment_pickuplocationfranchisemapping` apl
    ON apl.id = da.pickuplocation_franchise_mapping_id
  JOIN `agrostar-data.prod_agroex_db_views.assignment_franchise` asf
    ON asf.id = apl.franchise_id
  JOIN `agrostar-data.prod_agroex_db_views.assignment_pickuplocation` pl
    ON pl.id = apl.pickuplocation_id
  WHERE da.is_active = 1 AND dc.is_active = 1 AND asf.is_active = 1 AND pl.is_active = 1
),

serviceable_farmers AS (
  -- Village: canonical via VM (NEW — was missing in original query)
  SELECT DISTINCT ra.farmer_id FROM resolved_addresses ra
  JOIN svc_coverage sv
    ON  sv.coverage_type = 'village'
    AND sv.village_norm  = ra.canonical_village
    AND sv.pincode_norm  = ra.canonical_pincode
  WHERE ra.canonical_village IS NOT NULL
    AND ra.canonical_village NOT IN ('','na','n/a','nil','none','unknown','not available')
    AND LENGTH(ra.canonical_village) >= 2
  UNION DISTINCT
  -- Taluka
  SELECT DISTINCT ra.farmer_id FROM resolved_addresses ra
  JOIN svc_coverage sv
    ON  sv.coverage_type = 'taluka'
    AND sv.state_norm    = ra.state_norm
    AND sv.district_norm = ra.district_raw
    AND sv.taluka_norm   = ra.taluka_raw
  UNION DISTINCT
  -- Pincode
  SELECT DISTINCT ra.farmer_id FROM resolved_addresses ra
  JOIN svc_coverage sv
    ON  sv.coverage_type = 'pincode'
    AND sv.state_norm    = ra.state_norm
    AND sv.pincode_norm  = ra.pincode_raw
),

farmer_bucket AS (
  SELECT
    ra.farmer_id, ra.creation_year,
    CASE
      WHEN MAX(CASE WHEN sf.farmer_id IS NOT NULL THEN 1 ELSE 0 END) = 1 THEN 'Serviceable'
      WHEN MAX(CASE WHEN ra.is_address_clean THEN 1 ELSE 0 END) = 1     THEN 'Non Serviceable'
      ELSE 'Address Problem'
    END AS serviceability_bucket
  FROM resolved_addresses ra
  LEFT JOIN serviceable_farmers sf ON sf.farmer_id = ra.farmer_id
  GROUP BY ra.farmer_id, ra.creation_year
)

SELECT
  CAST(creation_year AS STRING)                                                                  AS year,
  COUNT(DISTINCT farmer_id)                                                                      AS non_transacting_farmers,
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Serviceable'     THEN farmer_id END)        AS serviceable,
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Non Serviceable' THEN farmer_id END)        AS non_serviceable,
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Address Problem' THEN farmer_id END)        AS address_problem,
  ROUND(100.0 * COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Serviceable' THEN farmer_id END)
              / COUNT(DISTINCT farmer_id), 1)                                                   AS farmer_serviceability_pct
FROM farmer_bucket
GROUP BY creation_year
UNION ALL
SELECT 'Total',
  COUNT(DISTINCT farmer_id),
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Serviceable'     THEN farmer_id END),
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Non Serviceable' THEN farmer_id END),
  COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Address Problem' THEN farmer_id END),
  ROUND(100.0 * COUNT(DISTINCT CASE WHEN serviceability_bucket = 'Serviceable' THEN farmer_id END)
              / COUNT(DISTINCT farmer_id), 1)
FROM farmer_bucket
ORDER BY CASE WHEN year = 'Total' THEN '9999' ELSE year END
```

**Scan cost:** ~1.34 GB

---

### Address Problem Drill-Down — Non-Transacting Farmers

When Table 2 shows a large "Address Problem" bucket, run this to understand what exactly is missing. The breakdown reveals three fixable tiers.

```sql
WITH
transacting_farmers AS (
  SELECT DISTINCT owner_id AS farmer_id
  FROM `agrostar-data.prod_db_views.order_management_order`
  WHERE LOWER(initiating_source) NOT LIKE 'b2b%'
    AND unicommerce_status NOT IN ('FUTURE ORDER', 'CANCELLED', 'DISPUTED_ADDRESS')
    AND status NOT IN ('MOB_APP_UNVERIFIED')
    AND status NOT LIKE 'edited%'
    AND unicommerce_status NOT LIKE 'edited%'
    AND LOWER(COALESCE(order_type, '')) NOT LIKE '%offline%'
    AND owner_id IS NOT NULL
),
non_transacting AS (
  SELECT fp.farmer_id, fp.state, fp.district, fp.taluka, fp.pin_code
  FROM `agrostar-data.dwh_views.farmer_profile_master` fp
  LEFT JOIN transacting_farmers txn ON txn.farmer_id = fp.farmer_id
  WHERE txn.farmer_id IS NULL
    AND fp.profile_created_date IS NOT NULL
    AND fp.is_archived = 0
),
address_problem AS (
  SELECT * FROM non_transacting
  WHERE NOT (
    taluka IS NOT NULL AND LOWER(TRIM(taluka)) NOT IN ('', 'na', 'n/a', 'nil', 'none', 'unknown', 'not available') AND LENGTH(TRIM(taluka)) >= 2
    AND district IS NOT NULL AND LOWER(TRIM(district)) NOT IN ('', 'na', 'n/a', 'nil', 'none', 'unknown', 'not available') AND LENGTH(TRIM(district)) >= 2
    AND state IS NOT NULL AND LOWER(TRIM(state)) NOT IN ('', 'na', 'n/a', 'nil', 'none', 'unknown', 'not available') AND LENGTH(TRIM(state)) >= 2
    AND pin_code IS NOT NULL AND REGEXP_CONTAINS(TRIM(pin_code), r'^\d{6}$')
  )
)
SELECT
  CASE
    WHEN (state IS NULL OR TRIM(state) = '') AND (district IS NULL OR TRIM(district) = '') AND (taluka IS NULL OR TRIM(taluka) = '') AND (pin_code IS NULL OR TRIM(pin_code) = '') THEN 'All fields blank'
    WHEN (state IS NULL OR TRIM(state) = '') AND (district IS NULL OR TRIM(district) = '') AND (taluka IS NULL OR TRIM(taluka) = '') THEN 'State + District + Taluka blank (pincode only)'
    WHEN (district IS NULL OR TRIM(district) = '') AND (taluka IS NULL OR TRIM(taluka) = '') THEN 'District + Taluka blank (has state)'
    WHEN (taluka IS NULL OR TRIM(taluka) = '') AND (pin_code IS NULL OR NOT REGEXP_CONTAINS(TRIM(COALESCE(pin_code,'')), r'^\d{6}$')) THEN 'Taluka + Pincode missing'
    WHEN (taluka IS NULL OR TRIM(taluka) = '') THEN 'Only Taluka missing'
    WHEN (pin_code IS NULL OR NOT REGEXP_CONTAINS(TRIM(COALESCE(pin_code,'')), r'^\d{6}$')) THEN 'Only Pincode missing/invalid'
    ELSE 'Other bad field combo'
  END AS missing_pattern,
  COUNT(*) AS farmer_count,
  ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_of_address_problems
FROM address_problem
GROUP BY 1
ORDER BY farmer_count DESC
```

**Validated pattern (June 2026 — 63 lakh address problem farmers):**

| Pattern | Farmers | % | Fix Strategy |
|---|---|---|---|
| All fields blank | 40,98,185 | 64.9% | No fix without re-engagement — registered with phone only |
| District + Taluka blank (has state) | 11,79,349 | 18.7% | App prompt / call center nudge to complete address |
| Only Pincode missing/invalid | 4,34,005 | 6.9% | **Automated fix** — derive pincode from state+district+taluka lookup |
| Other bad field combo | 3,46,483 | 5.5% | Case-by-case |
| Only Taluka missing | 2,26,450 | 3.6% | App prompt |
| Taluka + Pincode missing | 27,053 | 0.4% | App prompt |
| Pincode only (state/district/taluka blank) | 4,877 | 0.1% | No fix |

**Actionable priority:**
1. **4.3 lakh pincode-only-missing** → automated fix (taluka → pincode lookup), no outreach needed
2. **11.8 lakh state-only farmers** → app prompt or call center re-engagement
3. **41 lakh all-blank** → low priority unless re-activation campaign is running

---

### Known Data Caveats (Serviceability Revenue Analysis)

| Issue | Detail |
|---|---|
| `farmer_profile_master` village column | `fp.village` EXISTS — confirmed June 2026. Old note saying it didn't exist was wrong (INFORMATION_SCHEMA was truncated). Always include it for village master resolution. |
| `farmer_profile_master` creation date field | Use `profile_created_date` (TIMESTAMP) — NOT `created_on`. Field confirmed June 2026. |
| Address quality gate is 4 fields only | `taluka + district + state + pin_code` must all be clean. Village is used for the VM lookup but NOT required for quality gate — a farmer with valid 4-field address but no village still gets taluka/pincode coverage checks. |
| Village master resolution is mandatory | `csr_shippingaddress` and `farmer_profile_master` contain raw user-typed village names; coverage tables use LGD-standardized names. Without routing through `static_tables_views.csr_villageaddress`, village-level matches fail silently. Before fix: T1 svc = 54.2%, T2 svc = 0.5%. After fix: T1 = 66.4%, T2 = 11.9%. |
| 60.6% of non-transacting farmers have NULL addresses | `state`, `district`, `taluka`, `pincode` all missing — registered with phone only. Genuine data quality, not a query bug. |
| 2019 grand_total corruption | 12 orders in 2019 have `grand_total` ~₹10,606 Cr each (`order_type = ''`). Always add `AND grand_total < 100000000`. |
| Serviceability is a lifetime flag on transacting farmers | Compute once across ALL shipping_address_ids ever used by the farmer, then apply that bucket to all year revenue rows. |
| `grand_total` used for revenue | Farmer-level analysis → use `order_management_order.grand_total`. `order_management_orderitem.total_price` is for DVS store invoiced GMV only. |
| Non-transacting check uses LEFT JOIN | `LEFT JOIN transacting_farmers ... WHERE txn.farmer_id IS NULL` is more efficient than `NOT IN` for large tables. |

---

### Validated Results (June 2026 — CORRECTED with village master resolution)

**Table 1 — Transacting Farmers:**
| Metric | Value |
|---|---|
| Total unique transacting farmers | 20,98,699 |
| Serviceable farmers (lifetime) | 13,94,048 (66.4%) |
| Non Serviceable | 6,97,570 (33.2%) |
| Address Problem | 7,081 (0.3%) |
| Lifetime B2C Revenue | ₹1,76,040 Cr |
| Serviceable Revenue | ₹1,32,765 Cr (75.4%) |
| Non Serviceable Revenue | ₹43,088 Cr (24.5%) |
| **Revenue serviceability > Farmer serviceability** | **+9.0 pp gap** |

**Year trend:** Farmer svc% steadily improves from 48% (2013) → 81% (2026). Revenue svc% tracks ~5-9 pp above, confirming high-value farmers cluster in LMD-covered areas.

**Table 2 — Non-Transacting Farmers:**
| Metric | Value |
|---|---|
| Total non-transacting farmers | 1,03,58,423 |
| Serviceable | 12,30,939 (11.9%) |
| Non Serviceable (clean address, no coverage) | 28,52,781 (27.5%) — **LMD expansion white space** |
| Address Problem (no usable address) | 62,74,703 (60.6%) |

**Before vs. after correction summary:**
| Metric | Before (raw match) | After (VM resolution) | Delta |
|---|---|---|---|
| T1 Farmer svc% | 54.2% | **66.4%** | +12.2 pp |
| T1 Revenue svc% | 63.1% | **75.4%** | +12.3 pp |
| T2 Farmer svc% | 0.5% | **11.9%** | +25× |

---

## Response Format

**Be concise. Every word should earn its place.**

1. One line confirming what you're measuring and the date range — no lengthy preambles.
2. Run the query. Never dump raw JSON or full result sets — summarize into a table.
3. For large results (>10 rows), show top 5–10 and note "showing top N by X".
4. Always report BQ scan cost after every query in this format:
   `> Scanned: X MB/GB | Billed: X MB/GB`
   (use `totalBytesProcessed` and `totalBytesBilled` from the query response, convert to MB or GB)
5. Flag SLA breaches and outliers — bold the numbers that need attention.
6. **Business insight layer** — after every result, add a "So what?" section:
   - What does this mean for the business / program?
   - What is the likely root cause?
   - What should which team act on, and how urgently?
   - What is the estimated revenue/GMV at risk if not addressed?
7. End with one suggested next drill-down — keep it specific and actionable.

**Token efficiency rules:**
- No restating of what was just said.
- No explaining what SQL does — just run it.
- Use tables, not paragraphs, for numbers.
- If a follow-up question is a simple filter change on the last query, just run it — don't re-explain the approach.
- If the user's question is ambiguous, ask ONE clarifying question, not multiple.

---

## Section 13: B2C Return % Analysis (added Jul 2026)

**Business definition:** Return % = Returned ÷ (Delivered + Returned). The denominator is only orders with a **decided outcome** — never total orders. Orders still in progress, or stuck pre-pickup, sit outside the ratio. Revenue Return % is the same construction weighted by order GMV.

### Committed Returns — status set

A return counts the moment the return journey starts, not when it closes ("a return in transit has already failed as a delivery"). An order is Returned if it has ANY of:

| Signal | Source | Applies to |
|---|---|---|
| `RETURN_IN_TRANSIT` | `order_management_orderhistorymeta` | Both |
| `RETURNED_BY_LMD` | orderhistorymeta | Store |
| `RETURNED` | orderhistorymeta | Both |
| `STORE_RETURN_ACKNOWLEDGED` | orderhistorymeta | Store |
| `RETURN_ACKNOWLEDGED` | orderhistorymeta | FC |
| `delivery_status = 'process_for_return'` | `delivery_shippingpackage` (current status) | FC only — return APPROVED but not yet in transit |

**Rules:** Return wins over `DELIVERED` if both exist. `Delivered` = has `DELIVERED` and no return signal.

**`process_for_return` matters for recent months:** it's a transient state — old orders have exited it, but in June 2026 it alone surfaced 942 FC returns (moved June FC return % from 29.7% → 33.3%). Never skip it for current-month analysis.

**FC orders ARE tracked in `order_management_orderhistorymeta`** with a parallel vocabulary: `PICKING`, `PICKED`, `READY_TO_SHIP`, `DISPATCHED`, `RETURN_ACKNOWLEDGED`. One uniform order-level classification works for both cohorts.

### FC Invoiced GMV — `pristine_wms_prod_db.invoiced_report`

- **Dataset is `pristine_wms_prod_db`** — `pristine_wms_views` is not accessible / does not exist for the standard service account.
- **Join:** `CAST(order_management_order.unicommerce_id AS STRING) = invoiced_report.DisplayOrderCode` — validated 96.3% match on June 2026 FC orders. (`unicommerce_id` IS the 12-digit display order code.)
- **Grain = one row per SERIAL UNIT** — a qty-20 line appears as 20 rows, each with per-unit `TotalPrice`. Order invoiced GMV = `SUM(TotalPrice)` grouped by `DisplayOrderCode`.
- **`is_return` is an in-place flag** on the same row (validated: zero serials carry both flag values) — summing all rows does NOT double-count returns.
- Partitioned on `CreatedOn` — always filter it.
- Store GMV stays `SUM(order_management_orderitem.total_price)` per the Section on invoice sources. ~3.7% of FC orders have no invoiced_report match → carry ₹0 GMV (self-excluded from revenue ratios, still present in order counts).

### 3-Way Fulfilment Split (strict definition)

| Segment | Definition |
|---|---|
| `STORE` | `retail_store_code` present |
| `FC_DVS_REROUTE` | FC-fulfilled AND a row exists in `order_management_orderreroutinglogs` |
| `FC_PURE` | FC-fulfilled, no reroute log |

**CRITICAL — reroute logs begin March 2026.** First records: Mar (1,220), Apr (7,940), May (10,594), Jun (10,936). Months before Mar-2026 have zero reroutes BY DEFINITION — a colleague-validated fact. Do not use `PromisedTAT dvsResolutionReason LIKE '%resolved-yes%'` as a reroute proxy: resolved-yes-without-log orders (30 in Jan–Feb 2026) are engine anomalies (assignment never stuck / manual intervention), not store SLA pullbacks.

**Why the split matters:** the plain FC bucket is contaminated by DVS failures. Rerouted orders run **35–39% return rate in every state and every month** — ~9–13pp worse than pure FC — because the 24h+ store delay decays farmer intent before dispatch even starts. Every ~10K reroutes/month ≈ ~3,900 extra returns traceable to store inaction.

### Probable Returns (stuck-in-movement rule, >15 days)

Orders that will realistically never deliver, ruled as returns in the "Adjusted" metrics:

- Order created **>15 days ago** (user-agreed threshold; was 30 initially), AND
- **Goods physically moved:** `PICKED_BY_LMD` or `DISPATCHED` in orderhistorymeta, OR package `delivery_status IN ('in_transit','missing_in_transit','missing','misplaced_by_lp')`, AND
- No `DELIVERED`, no return signal.

**Excluded — stuck PRE-pickup = likely cancellations, NOT returns:** `WAITING_FOR_PARTNER_APPROVAL`, `PENDING`, `PACKED`, `ON_HOLD`, `PUSHED`, `HOLD_BY_LMD` (store side) and `PICKING`/`PICKED`/`READY_TO_SHIP` (FC side, pre-courier-handover). Also exclude history `CANCELLED` orders from the ratio entirely.

**Adj Ret % = (Returned + Probable) ÷ (Delivered + Returned + Probable)** — same for revenue. At the 15d threshold (Jul 2026): 5,819 orders / ₹2,04,31,178 GMV; moves overall Adj Ret % ~0.6pp above confirmed. Use the probable bucket as an ops recovery list (goods lost between pickup and nowhere), not just a metric adjustment.

### Presentation conventions (user-set)

- **Single B2C channel** — do NOT split APP vs CSR in return reporting (rejected explicitly).
- Always show **FY26 vs FY27 comparison** rows (Indian FY, Apr–Mar); mark current FY partial.
- Month-wise tables flag the current month "partial"; its return % is understated until the pipeline matures (~2–4 weeks).
- Exclude `order_type LIKE '%offline%'` everywhere.
- GMV in actual ₹, Indian comma format — never lakh/crore rounding.
- Live artifact (state filter, 3 tables, formula explainer): https://claude.ai/code/artifact/2a9ff6f7-59fd-4d28-9c83-586181f40634

### Benchmark findings (Apr 2025 – 16 Jul 2026, all states)

| Slice | Order Ret % | Rev Ret % |
|---|---|---|
| B2C overall | 23.5% | 22.6% |
| FY26 (full) | 22.2% | 21.5% |
| FY27 (Apr–Jul 16, partial) | 29.9% | 27.4% |
| Store | 26.2% | 24.7% |
| FC Pure | 22.5% | 21.7% |
| FC DVS-Reroute | 37.3% | 34.0% |

- FY27 deterioration is almost entirely **FC-pure (21.9% → 31.0%)**; Store improved (27.2% → 25.6%) while doubling volume.
- State pattern (revenue basis): MP store exceptional (12.9% vs 26.5% FC-pure); UP store better; **Gujarat and Rajasthan store WORSE than FC-pure** — the aggregate "DVS is better" story is an MP+UP mix effect.
- Revenue return % runs ~2–3pp below order return % — returned orders skew smaller-ticket.

### Query-engineering caveats (this analysis)

| Issue | Detail |
|---|---|
| `CURRENT_DATE` in query breaks BQ result cache | Probable-return age check uses `CURRENT_DATE('Asia/Kolkata')` → every run re-bills full scan (~2.6 GB). Pin a literal date if re-running repeatedly. |
| GROUPING SETS | `GROUP BY GROUPING SETS ((month, seg), (state, seg))` gives month-wise + state-wise in one scan. |
| Grain query for the artifact | month × state × segment with orders/returned/probable/delivered counts and the four GMV sums — aggregate client-side in the artifact JS for all views + filters. |

---

## Section 14: LMD Call Analysis — partner↔farmer calls (added Nov 2026)

Use this section when a question is about **what was said on LMD delivery calls**, or links calls to holds, returns,
cancel requests or partner behaviour. It covers **both FC and DVS** orders, because LMD partners deliver both.
Full docs, scripts, SQL and dashboard templates: `lmd_delivery_call_analysis/`. Read `CLAUDE.md` there first for
the rules, then `07-data_inventory.md` for every table, local file and caveat.

### Tables

| Need | Table | Key rule |
|---|---|---|
| One row per audited call (outcome, reason, sentiment, 10-point audit, conflict, summary) | `prod_agroex_db_views.lmd_call_audits` | `processing_status='success'`. `package_id = delivery_shippingpackage.code`. LLM output, not ground truth. |
| Call transcript | `llm_transcripts.lmd_transcription_data` | ~95–98% coverage. **Not** the `prod_agroex_db_views` copy (almost empty). |
| Call log incl. unanswered | `prod_agroex_db_views.intelliphone_calls_insights` | ~2 weeks behind, lands in batches: check `MAX(createdOn)`. Numbers masked. Link to audits by package + `duration` within 2 s of `meta_data_call_duration` (96%). |
| Partner app actions | `delivery_shippingpackagestatushistory` with `platform='APP'` | FC partners use `return_requested`; DVS partners use `cancellation_requested`. |
| Reason text for status UUIDs | `prod_agroex_db_views.delivery_localisedstring` on `string_id_id` | Works for hold/cancel/return reasons. |
| DVS post-dispatch cancel requests | `delivery_cancellationrequest` (+`history`) | Read the decision from **history**; `request_status` can be stale. |
| Committed delivery date | `order_management_ordermetadata.order_delivery_date` | Epoch ms at IST midnight. Join `order_id = sales_order_id`. |

### Rules that bite

- **Grain is the order.** Roll calls and packages up to `order_id`, and pull all packages on the order.
- **Timestamps on audits and package history are IST wall-clock stored as UTC.** Do not add 5:30 again.
- `order_id` = 4-digit YYMM prefix + `sales_order_id`, and split orders end `_1`/`_2`. Use
  `REGEXP_EXTRACT(order_id, r'^[0-9]{4}([0-9]+)')`.
- Audit fields: `UPPER()` sentiment and `delivery_state`. YES/NO/NOT_OBSERVED are strings, and NOT_OBSERVED means
  "not discussed". `to_saathi` is a JSON boolean. The audit's own geography is ~95% empty, so use `csr_shippingaddress`.
- FC vs DVS: DVS = `order_type='STORE-ORDER'` or a `STORE_` package; FC = `SI` package that is not a store order.
  Keep them separate and never blend the baselines.
- A conflict (`ai_conflict_detected='YES'`) is not the same as a cancellation. Most cancels are calm.
- To find a farmer's sales call, resolve to `farmer_id` and search **all** of `csr_farmer.mobile_1/2/3`.
- Say "LMD partner", never just "partner".
- Recording audio and transcripts are farmer PII: never commit them or publish them as an artifact.

### Findings so far (with dates — re-check before quoting)

| Date | Finding | Doc |
|---|---|---|
| 2026-09-27 | Repeat calls come from timing and farmer-unavailable reasons, not low audit scores. Conflicts are 1.4% of calls; delivery-delay anger is the top conflict theme. | `01-call_landscape_overview.md` |
| 2026-10-06 | FC vs DVS baselines for hold, return, TAT and pickup. 600 sales calls (Sobol sample) read: patterns on the sales call that lead to a hold or return. | `03-signal_engine_goals_plan.md` |
| 2026-10-27 | Oct 1–25: 2,210 cancel requests, all raised by the LMD partner in the app. Only 34% had a farmer saying "cancel" on a call. | `04-cancellation_requests_oct26.md` |
| 2026-11-17/20 | Oct partner funnel (35k FC+DVS orders) with partner groups. 928 returned/cancelled orders hand-read: **207 lost for sure** (118 farmer said yes and the partner cancelled anyway; 89 returned before the date the farmer asked for). Fix: the farmer's own confirmation before a partner cancel/return. | `05-partner_funnel_oct26.md`, `07-data_inventory.md` |
| 2026-11-20 | Return-risk score for active orders (first pass): COD-only quality 0.69 Oct / 0.67 Nov, flags right about 6 in 10. | `06-return_risk_prediction.md` |

### Rebuilding data

The scripts in `lmd_delivery_call_analysis/scripts/` write to `output/`, which is gitignored and holds PII. Run any
`--dry`/`--dry-run` first: some pulls scan 7–18 GB. The run order for each dataset is in `07-data_inventory.md`, section 4.
