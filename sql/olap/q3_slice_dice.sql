-- Q3  SLICE & DICE: only ONLINE transactions (slice) at NIGHT in 2018-2019 by HIGH-spend
-- customers (dice), broken down by merchant category. Uses the SCD2 customer version
-- that was valid at transaction time.
SELECT m.mcc_category,
       COUNT(*)                                         AS txn_count,
       SUM(f.is_fraud)                                  AS fraud_count,
       ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4)     AS fraud_pct,
       ROUND(AVG(f.amount), 2)                          AS avg_amount
FROM   dwh.fact_transaction f
JOIN   dwh.dim_channel  c  ON c.channel_key = f.channel_key
JOIN   dwh.dim_time     t  ON t.time_key    = f.time_key
JOIN   dwh.dim_date     d  ON d.date_key    = f.date_key
JOIN   dwh.dim_customer cu ON cu.customer_sk = f.customer_sk
JOIN   dwh.dim_merchant m  ON m.merchant_sk = f.merchant_sk
WHERE  c.channel_name = 'Online'
  AND  t.time_band    = 'Night (00-05)'
  AND  d.year BETWEEN 2018 AND 2019
  AND  f.date_key BETWEEN 20180101 AND 20191231      -- lets the planner prune partitions
  AND  cu.spend_tier  = 'High'
GROUP  BY m.mcc_category
ORDER  BY fraud_count DESC;
