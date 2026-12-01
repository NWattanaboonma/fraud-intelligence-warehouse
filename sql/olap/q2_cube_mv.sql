-- Q2 rewritten for configuration C: CUBE over the pre-aggregated materialized view
SELECT region, mcc_category, channel_name,
       SUM(txn_count)                                          AS txn_count,
       SUM(fraud_count)                                        AS fraud_count,
       ROUND(100.0 * SUM(fraud_count) / SUM(txn_count), 4)     AS fraud_pct
FROM   dwh.mv_region_category_channel
GROUP  BY CUBE (region, mcc_category, channel_name)
ORDER  BY fraud_count DESC;
