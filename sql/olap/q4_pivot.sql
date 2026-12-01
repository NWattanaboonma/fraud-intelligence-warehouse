-- Q4  PIVOT: merchant categories as rows, channels as columns, fraud rate (%) in cells
SELECT m.mcc_category,
       ROUND(100.0 * SUM(f.is_fraud) FILTER (WHERE c.channel_name = 'Swipe')
             / NULLIF(COUNT(*) FILTER (WHERE c.channel_name = 'Swipe'), 0), 4)  AS swipe_fraud_pct,
       ROUND(100.0 * SUM(f.is_fraud) FILTER (WHERE c.channel_name = 'Chip')
             / NULLIF(COUNT(*) FILTER (WHERE c.channel_name = 'Chip'), 0), 4)   AS chip_fraud_pct,
       ROUND(100.0 * SUM(f.is_fraud) FILTER (WHERE c.channel_name = 'Online')
             / NULLIF(COUNT(*) FILTER (WHERE c.channel_name = 'Online'), 0), 4) AS online_fraud_pct,
       COUNT(*)                                                                  AS txn_count
FROM   dwh.fact_transaction f
JOIN   dwh.dim_merchant m ON m.merchant_sk = f.merchant_sk
JOIN   dwh.dim_channel  c ON c.channel_key = f.channel_key
GROUP  BY m.mcc_category
ORDER  BY online_fraud_pct DESC NULLS LAST;
