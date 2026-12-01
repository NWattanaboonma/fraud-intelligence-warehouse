# Enterprise Bus Matrix – Fraud Intelligence Warehouse

Rows = business processes (one fact table each). Columns = **conformed dimensions** shared across processes.
An **X** means the fact table joins to that dimension.

| Business process | Fact table | Grain | Date | Time | Customer | Card | Merchant | Location | Channel | Error |
|---|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| Card transaction | `fact_transaction` (transaction) | one card transaction | X | X | X | X | X | X | X | X |
| Customer daily activity | `fact_customer_daily` (periodic snapshot) | one customer per day | X | | X | | | | | |
| *Fraud case / chargeback (planned, not built)* | *`fact_fraud_case` (accumulating snapshot)* | *one reported fraud case* | *X* | | *X* | *X* | *X* | | | |

## Dimension summary

| Dimension | Rows | Type | Key design point |
|---|---:|---|---|
| dim_date | 2,191 | Conformed, static | 2014-2019; `is_holiday` from US holiday reference data |
| dim_time | 1,440 | Conformed, static | one row per minute; `time_band` for night/day analysis |
| dim_customer | 4,954 | **SCD Type 2** | new version when `age_band` or `spend_tier` changes; `effective_from/to`, `is_current` |
| dim_card | 9,045 | **SCD Type 2** | 2,899 cards get a second version after a PIN change |
| dim_merchant | 71,193 | **SCD Type 3** | `current_activity_level` (2019) + `previous_activity_level` (2018) side by side |
| dim_location | 24,476 | Conformed | city → state → Census division → region; country for foreign merchants |
| dim_channel | 3 | Static | Swipe / Chip / Online, `is_card_present` |
| dim_error | 22 | **Junk dimension** | every combination of the 7 error flags in one small table |

`transaction_id` in `fact_transaction` is a **degenerate dimension**: a business identifier with no attributes of its own, so it lives in the fact table instead of a separate dimension.

## Why these design choices

- **Two SCD types, two different questions.** Type 2 keeps full history when we need to know *what the customer looked like at the time of the transaction* (point-in-time correct features, no leakage). Type 3 keeps only current + previous when a single before/after comparison is enough (merchant activity 2018 → 2019).
- **Spend tier uses the previous year's spend.** The tier valid in year Y is computed from year Y-1, so it is known on 1 January and never uses information from the future.
- **Merchant SCD3 uses volume, not fraud labels.** A label-based attribute (e.g. merchant fraud rate) would leak the target into the mining models.
- **Separate location dimension.** Location has its own hierarchy (city → region) and is shared by ~71k merchants; keeping it apart avoids repeating it in every merchant row.
