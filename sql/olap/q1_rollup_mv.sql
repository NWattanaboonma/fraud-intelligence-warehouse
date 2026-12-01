-- Q1 rewritten for configuration C: ROLLUP over the pre-aggregated materialized view
SELECT year, quarter, month,
       SUM(txn_count)                                          AS txn_count,
       SUM(fraud_count)                                        AS fraud_count,
       ROUND(100.0 * SUM(fraud_count) / SUM(txn_count), 4)     AS fraud_pct
FROM   dwh.mv_fraud_by_month
GROUP  BY ROLLUP (year, quarter, month)
ORDER  BY year, quarter, month;
