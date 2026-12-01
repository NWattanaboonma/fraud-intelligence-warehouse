-- Q5  WINDOW FUNCTION: days in 2019 where a customer spent far more than their own
-- 30-day moving average (behavior deviation - the idea behind H2).
-- Uses the periodic-snapshot fact; customer versions (SCD2) are rolled up to user_id.
WITH daily AS (
    SELECT cu.user_id, d.full_date, SUM(s.total_amount) AS spend, SUM(s.fraud_count) AS fraud
    FROM   dwh.fact_customer_daily s
    JOIN   dwh.dim_customer cu ON cu.customer_sk = s.customer_sk
    JOIN   dwh.dim_date     d  ON d.date_key     = s.date_key
    GROUP  BY cu.user_id, d.full_date
), w AS (
    SELECT user_id, full_date, spend, fraud,
           AVG(spend) OVER (PARTITION BY user_id ORDER BY full_date
                            RANGE BETWEEN INTERVAL '30 days' PRECEDING
                                      AND INTERVAL '1 day'  PRECEDING) AS avg_30d
    FROM   daily
)
SELECT user_id, full_date, spend, ROUND(avg_30d, 2) AS avg_30d,
       ROUND(spend / NULLIF(avg_30d, 0), 1)         AS times_normal,
       fraud                                         AS fraud_txn_that_day
FROM   w
WHERE  full_date >= DATE '2019-01-01' AND avg_30d > 0
ORDER  BY times_normal DESC
LIMIT  10;
