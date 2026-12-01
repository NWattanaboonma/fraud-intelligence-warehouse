-- Q1  ROLL-UP / DRILL-DOWN: fraud rate along the time hierarchy year > quarter > month
-- Answers H1 (when does fraud happen?). NULL in quarter/month = subtotal row.
SELECT d.year, d.quarter, d.month,
       COUNT(*)                                         AS txn_count,
       SUM(f.is_fraud)                                  AS fraud_count,
       ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4)     AS fraud_pct
FROM   dwh.fact_transaction f
JOIN   dwh.dim_date d ON d.date_key = f.date_key
GROUP  BY ROLLUP (d.year, d.quarter, d.month)
ORDER  BY d.year, d.quarter, d.month;
