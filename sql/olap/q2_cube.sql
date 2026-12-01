-- Q2  CUBE: fraud rate for every combination of region x merchant category x channel
-- (3 dimensions joined). Answers H1 (where / what kind of merchant / which channel?).
SELECT l.region, m.mcc_category, c.channel_name,
       COUNT(*)                                         AS txn_count,
       SUM(f.is_fraud)                                  AS fraud_count,
       ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4)     AS fraud_pct
FROM   dwh.fact_transaction f
JOIN   dwh.dim_location l ON l.location_sk = f.location_sk
JOIN   dwh.dim_merchant m ON m.merchant_sk = f.merchant_sk
JOIN   dwh.dim_channel  c ON c.channel_key = f.channel_key
GROUP  BY CUBE (l.region, m.mcc_category, c.channel_name)
ORDER  BY fraud_count DESC;
