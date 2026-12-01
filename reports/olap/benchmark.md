# OLAP Benchmark

_Generated 2026-12-01 06:38; median of 3 runs after 1 warm-up_

## Query time (ms)

| Query | A: baseline | B: keys+indexes | C: partitions+MV | Speed-up B | Speed-up C |
|---|---|---|---|---|---|
| Q1 Roll-up (year>quarter>month) | 3,350 | 3,183 | 0 | 1.1x | 8,552.1x |
| Q2 Cube (region x category x channel) | 10,418 | 11,159 | 1 | 0.9x | 7,336.3x |
| Q3 Slice & dice (online, night, high spenders) | 385 | 400 | 298 | 1.0x | 1.3x |
| Q4 Pivot (category x channel) | 1,377 | 1,701 | 1,449 | 0.8x | 1.0x |
| Q5 Window (spend vs own 30-day avg) | 5,858 | 6,671 | 6,188 | 0.9x | 0.9x |
| **Total** | **21,389** | **23,114** | **7,937** | **0.9x** | **2.7x** |

## Cost of each optimisation

| Step | Build time |
|---|---|
| B: PK + FK + indexes | 49.7 s |
| C: partitions + materialized views | 28.2 s |

## Storage (schema dwh)

| Object | Type | Total size | Of which indexes |
|---|---|---|---|
| fact_transaction | table | 2,436.1 MB | 1,009.5 MB |
| fact_transaction_p | partitioned table | 1,937.0 MB | 510.4 MB |
| fact_customer_daily | table | 277.5 MB | 53.9 MB |
| dim_merchant | table | 12.8 MB | 3.7 MB |
| dim_location | table | 3.5 MB | 0.5 MB |
| dim_card | table | 2.2 MB | 0.5 MB |
| dim_customer | table | 1.4 MB | 0.3 MB |
| dim_date | table | 0.4 MB | 0.1 MB |
| dim_time | table | 0.2 MB | 0.1 MB |
| dim_channel | table | 0.0 MB | 0.0 MB |
| dim_error | table | 0.0 MB | 0.0 MB |
| mv_region_category_channel | materialized view | 0.0 MB | 0.0 MB |
| mv_fraud_by_month | materialized view | 0.0 MB | 0.0 MB |

Plans: `reports/olap/plans/`  ·  Query answers: `reports/olap/results/`