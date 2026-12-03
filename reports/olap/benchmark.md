# OLAP Benchmark

_Generated 2026-12-02 07:05; median of 3 runs after 1 warm-up_

## Query time (ms)

| Query | A: baseline | B: keys+indexes | C: partitions+MV | Speed-up B | Speed-up C |
|---|---|---|---|---|---|
| Q1 Roll-up (year>quarter>month) | 3,164 | 2,948 | 1 | 1.1x | 6,142.2x |
| Q2 Cube (region x category x channel) | 9,495 | 9,119 | 1 | 1.0x | 8,808.0x |
| Q3 Slice & dice (online, night, high spenders) | 383 | 341 | 279 | 1.1x | 1.4x |
| Q4 Pivot (category x channel) | 1,339 | 1,314 | 1,628 | 1.0x | 0.8x |
| Q5 Window (spend vs own 30-day avg) | 5,631 | 5,704 | 5,664 | 1.0x | 1.0x |
| **Total** | **20,011** | **19,425** | **7,572** | **1.0x** | **2.6x** |

## Cost of each optimisation

| Step | Build time |
|---|---|
| B: PK + FK + indexes | 46.3 s |
| C: partitions + materialized views | 25.6 s |

## Storage (schema dwh)

| Object | Type | Total size | Of which indexes |
|---|---|---|---|
| fact_transaction | table | 2,436.0 MB | 1,009.5 MB |
| fact_transaction_p | partitioned table | 1,937.0 MB | 510.4 MB |
| fact_customer_daily | table | 277.5 MB | 53.9 MB |
| dim_merchant | table | 12.9 MB | 3.7 MB |
| dim_location | table | 3.4 MB | 0.5 MB |
| dim_card | table | 2.2 MB | 0.5 MB |
| dim_customer | table | 1.4 MB | 0.3 MB |
| dim_date | table | 0.4 MB | 0.1 MB |
| dim_time | table | 0.2 MB | 0.1 MB |
| dim_channel | table | 0.0 MB | 0.0 MB |
| dim_error | table | 0.0 MB | 0.0 MB |
| mv_region_category_channel | materialized view | 0.0 MB | 0.0 MB |
| mv_fraud_by_month | materialized view | 0.0 MB | 0.0 MB |

Plans: `reports/olap/plans/`  ·  Query answers: `reports/olap/results/`